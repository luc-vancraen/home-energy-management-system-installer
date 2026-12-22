"""ems_tarieven - netkosten en heffingen met een ingangsdatum, en de jaarlijkse controle op nieuwe tarieven.

De waarden in [tarief] van ems.ini gelden vanaf het begin. Bevestigt de gebruiker een nieuw tarief, dan komt er een
sectie [tarief_JJJJMMDD] bij met enkel wat vanaf die dag anders is (EUR, altijd excl. btw). Elke dag wordt dus
gerekend met wat toen gold: een nieuw tarief verandert nooit de kosten van vroegere dagen.

Waar nieuwe tarieven vandaan komen:
  - Fluvius (Vlaanderen): meegeleverd voor de gekende jaren (ems_netgebieden); staat het volgende jaar er nog niet
    in, dan leest dagelijks() het Excelbestand van de Vlaamse Nutsregulator (vanaf november).
  - Federale heffingen: de stappen die al in de wet staan (ems_netgebieden.HEFFINGEN_PERIODEN).
  - Groenestroom en WKK: de tariefkaart van de gekozen leverancier, als die automatisch te lezen is.
Er wordt niets vanzelf toegepast: de gebruiker ziet oud en nieuw naast elkaar en bevestigt (Instellingen).
De energieprijs van het contract blijft er altijd buiten: een vast contract volgt de nieuwe tariefkaarten niet.
"""
import html
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request
import copy
import xml.etree.ElementTree as ET
import zipfile
from datetime import date, timedelta

import ems_common as ec
import ems_netgebieden as ng

NET = ("distributie_eur_kwh", "capaciteit_eur_kw_jaar", "databeheer_eur_jaar")
HEFFING = ("energiebijdrage_eur_kwh", "accijns_eur_kwh")
CERT = ("groenestroom_eur_kwh", "wkk_eur_kwh")
SLEUTELS = NET + HEFFING + CERT
LABELS = {
    "distributie_eur_kwh": ("Distributie (afnametarief)", 100, "c€/kWh", 4),
    "capaciteit_eur_kw_jaar": ("Capaciteitstarief", 1, "€/kW/jaar", 2),
    "databeheer_eur_jaar": ("Databeheer", 1, "€/jaar", 2),
    "energiebijdrage_eur_kwh": ("Energiebijdrage", 100, "c€/kWh", 4),
    "accijns_eur_kwh": ("Bijzondere accijns", 100, "c€/kWh", 4),
    "groenestroom_eur_kwh": ("Groenestroomcertificaten", 100, "c€/kWh", 4),
    "wkk_eur_kwh": ("Warmtekrachtcertificaten (WKK)", 100, "c€/kWh", 4),
}
VOORUIT_DAGEN = 62                       # zo lang vooraf een nieuw tarief al tonen
_SECTIE_RE = re.compile(r"^tarief_(\d{4})(\d{2})(\d{2})$")
_DATA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")
VNR_PAGINA = ("https://www.vlaamsenutsregulator.be/elektriciteit-en-aardgas/nettarieven/"
              "hoeveel-bedragen-de-distributienettarieven")
_MAX_BYTES = 10_000_000
_AGENT = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) hems-meting/1.0"}


# ---------- tarieven met ingangsdatum ----------

def sectie(datum):
    return f"tarief_{datum:%Y%m%d}"


def _deel(cfg):
    """Deler om de waarden van [tarief] naar excl. btw om te rekenen."""
    incl = ec.cfg_str(cfg, "tarief", "bedragen", "excl") == "incl"
    return 1 + ec.cfg_float(cfg, "tarief", "btw_procent", 6.0) / 100 if incl else 1.0


def basis(cfg):
    """De netkosten en heffingen uit [tarief], excl. btw."""
    d = _deel(cfg)
    return {k: ec.cfg_float(cfg, "tarief", k, 0.0) / d for k in SLEUTELS}


def periodes(cfg):
    """[(ingangsdatum, {sleutel: EUR excl. btw})], oudste eerst."""
    uit = []
    for s in cfg.sections():
        m = _SECTIE_RE.match(s)
        if not m:
            continue
        try:
            vanaf = date(*map(int, m.groups()))
        except ValueError:
            continue
        w = {}
        for k in SLEUTELS:
            if ec.cfg_str(cfg, s, k):
                x = ec.cfg_float(cfg, s, k, None)
                if x is not None:
                    w[k] = x
        uit.append((vanaf, w))
    return sorted(uit, key=lambda x: x[0])


def _op(basiswaarden, lijst, datum):
    w = dict(basiswaarden)
    for vanaf, anders in lijst:
        if vanaf <= datum:
            w.update(anders)
    return w


def geldig(cfg, datum):
    """Netkosten en heffingen (EUR excl. btw) die op deze dag gelden."""
    return _op(basis(cfg), periodes(cfg), datum)


# ---------- contract met ingangsdatum ----------
# [tarief] = het contract tot de eerste wissel; daarna een sectie [contract_JJJJMMDD] per nieuw contract, met dezelfde
# sleutels. Bedragen daarin zijn altijd excl. btw (teruglevering: zonder btw), wat er ook bij 'bedragen' staat.
_CONTRACT_BTW = ("dag_eur_kwh", "nacht_eur_kwh", "formule_toeslag_eur_mwh", "blok_eur_kwh", "vast_eur_jaar")
CONTRACT = _CONTRACT_BTW + (
    "soort", "leverancier", "dag_start_uur", "dag_einde_uur", "weekend_als_nacht", "formule_factor", "blok_kwh_jaar",
    "blok_verdeling", "blok_doorschuiven", "injectie_soort", "injectie_eur_kwh", "injectie_factor",
    "injectie_toeslag_eur_mwh", "injectie_min_eur_kwh")
_CONTRACT_RE = re.compile(r"^contract_(\d{4})(\d{2})(\d{2})$")


def contract_sectie(datum):
    return f"contract_{datum:%Y%m%d}"


def contractdata(cfg):
    """Ingangsdatums van de contracten na het eerste, oudste eerst."""
    uit = []
    for s in cfg.sections():
        m = _CONTRACT_RE.match(s)
        if m:
            try:
                uit.append(date(*map(int, m.groups())))
            except ValueError:
                pass
    return sorted(uit)


def contract_vanaf(cfg, datum):
    """Ingangsdatum van het contract dat op deze dag geldt; None = het eerste contract, in [tarief]."""
    return max((d for d in contractdata(cfg) if d <= datum), default=None)


def met_contract(cfg, datum):
    """De configuratie met in [tarief] het contract dat op deze dag geldt, genoteerd zoals 'bedragen' zegt."""
    geldige = [d for d in contractdata(cfg) if d <= datum]
    if not geldige:
        return cfg
    uit, deel = copy.deepcopy(cfg), _deel(cfg)
    for d in geldige:
        s = contract_sectie(d)
        for k in CONTRACT:
            if not cfg.has_option(s, k):
                continue
            if k in _CONTRACT_BTW:
                x = ec.cfg_float(cfg, s, k, None)
                if x is not None:
                    uit.set("tarief", k, repr(x * deel))
            else:
                uit.set("tarief", k, ec.cfg_str(cfg, s, k))
    return uit


# ---------- gekende officiële tarieven ----------

def _bestand(jaar):
    return os.path.join(_DATA, f"nettarieven-{jaar}.json")


def nettarieven(jaar):
    """{netgebied: {distributie, capaciteit, databeheer}} van dat jaar, of None als het (nog) niet gekend is."""
    if jaar in ng.NETTARIEVEN:
        return ng.NETTARIEVEN[jaar]
    try:
        with open(_bestand(jaar), encoding="utf-8") as f:
            return keur_nettarieven(json.load(f)["netgebieden"], jaar)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def keur_nettarieven(t, jaar):
    """Gooit ValueError als een gelezen tabel niet volledig of niet geloofwaardig is."""
    if set(t) != set(ng.NETGEBIEDEN):
        raise ValueError("niet alle netgebieden gevonden")
    vorig = ng.NETTARIEVEN[max(ng.NETTARIEVEN)]
    for g, w in t.items():
        for k in NET:
            x = w[k]
            if not isinstance(x, (int, float)) or not 0.4 * vorig[g][k] <= x <= 2.5 * vorig[g][k]:
                raise ValueError(f"{g} {k} = {x}: niet geloofwaardig voor {jaar}")
    return t


def lees_vnr_excel(data, jaar):
    """Het overzichtsblad van de Vlaamse Nutsregulator (digitale meter, excl. btw) -> tabel per netgebied."""
    n = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        def xml(naam):
            if z.getinfo(naam).file_size > 4 * _MAX_BYTES:
                raise ValueError("Excelbestand te groot")
            return ET.fromstring(z.read(naam))
        teksten = ["".join(t.text or "" for t in s.iter(n + "t")) for s in xml("xl/sharedStrings.xml")]
        cellen = {}
        for c in xml("xl/worksheets/sheet1.xml").iter(n + "c"):
            v = c.find(n + "v")
            if v is not None and v.text is not None:
                cellen[c.get("r")] = teksten[int(v.text)] if c.get("t") == "s" else v.text
    alles = " ".join(str(x) for x in cellen.values())
    if f"01/01/{jaar} t.e.m. 31/12/{jaar}" not in alles or "ELEKTRICITEIT" not in alles:
        raise ValueError(f"dit bestand geldt niet voor {jaar}")

    def rij(kol, tekst, vanaf=1, tot=200):
        for r in range(vanaf, tot):
            if " ".join(cellen.get(f"{kol}{r}", "").lower().split()).startswith(tekst):
                return r
        raise ValueError(f"regel '{tekst}' niet gevonden")
    start = rij("A", "exclusief btw")
    if "digitale meter" not in cellen.get(f"B{start}", "").lower():
        raise ValueError("onverwachte opbouw: geen blok voor de digitale meter")
    eind = rij("A", "inclusief", start)
    rijen = {}
    for sleutel, tekst, eenheid, deel in (
            ("capaciteit_eur_kw_jaar", "capaciteitstarief - gemiddelde maandpiek", "EUR/kW/jaar", 1),
            ("distributie_eur_kwh", "totaal kwh-tarief", "EUR/MWh", 1000),
            ("databeheer_eur_jaar", "tarief databeheer", "EUR/jaar", 1)):
        r = rij("B", tekst, start, eind)
        if cellen.get(f"C{r}", "").strip() != eenheid:
            raise ValueError(f"onverwachte eenheid bij '{tekst}'")
        rijen[sleutel] = (r, deel)
    uit = {}
    for ref, tekst in cellen.items():
        m = re.fullmatch(r"([A-Z]+)(\d+)", ref)
        if not m or int(m.group(2)) >= start:
            continue
        naam = " ".join(tekst.split()).lower()
        for g, w in ng.NETGEBIEDEN.items():
            if naam == w["naam"].lower():
                uit[g] = {k: round(float(cellen[f"{m.group(1)}{r}"]) / d, 2 if k == "databeheer_eur_jaar" else 7) for k, (r, d) in rijen.items()}
    return keur_nettarieven(uit, jaar)


def _haal(url, timeout=30):
    if urllib.parse.urlparse(url).scheme != "https":
        raise ValueError("enkel https-adressen")
    with urllib.request.urlopen(urllib.request.Request(url, headers=_AGENT), timeout=timeout) as r:
        data = r.read(_MAX_BYTES + 1)
    if len(data) > _MAX_BYTES:
        raise ValueError("bestand te groot")
    return data


def _links(pagina, basis_url):
    tekst = pagina.decode("utf-8", "replace")
    return [urllib.parse.urljoin(basis_url, html.unescape(h)) for h in re.findall(r"""href=["']([^"']+)["']""", tekst)]


def haal_nettarieven(jaar):
    """Zoek en bewaar de tarieven van dat jaar. Geeft True als ze nieuw binnen zijn."""
    if nettarieven(jaar):
        return False
    for url in _links(_haal(VNR_PAGINA), VNR_PAGINA):
        host = urllib.parse.urlparse(url).hostname or ""
        if (host == "vlaamsenutsregulator.be" or host.endswith(".vlaamsenutsregulator.be")) and re.search(
                rf"distributienettarieven elektriciteit {jaar}[^/]*\.xlsx", urllib.parse.unquote(url), re.I):
            t = lees_vnr_excel(_haal(url), jaar)
            os.makedirs(_DATA, exist_ok=True)
            ec._schrijf_atomair(_bestand(jaar), json.dumps({"bron": url, "netgebieden": t}, indent=1), 0o644)
            return True
    return False


# ---------- tariefkaart van de leverancier (groenestroom + WKK) ----------

MAANDEN = ("januari", "februari", "maart", "april", "mei", "juni", "juli", "augustus", "september", "oktober",
           "november", "december")


def _getal(s):
    return float(s.replace(".", "").replace(",", ".")) if "," in s else float(s)


def _van_pagina(url, patroon):
    return [u for u in _links(_haal(url), url) if re.search(patroon, u)]


def _ev_urls(m):
    vorige = m - timedelta(days=1)
    return [f"https://www.energyvision.be/sites/default/files/{d:%Y-%m}/EV-{m:%m%y}-{c}-nl.pdf"
            for c in ("GS5JV", "GS3JV", "GSDYN") for d in (vorige, m)]


# id: naam, pagina met de tariefkaarten (None = niet gekend), en voor wie automatisch te lezen is: de adressen van de
# kaart van een maand, het patroon van groenestroom (+ WKK apart) in c€/kWh of €/kWh, en of dat incl. btw is.
LEVERANCIERS = {
    "energyvision": {"naam": "EnergyVision", "pagina": "https://www.energyvision.be/nl-be/tariefkaart",
                     "urls": _ev_urls, "patroon": r"Kosten GSC en WKC geldig voor ([\d,]+) €cent/kWh", "incl": True},
    "eneco": {"naam": "Eneco", "pagina": "https://eneco.be/nl/elektriciteit-gas/tariefkaarten/",
              "urls": lambda m: _van_pagina("https://eneco.be/nl/elektriciteit-gas/tariefkaarten/", r"ENECO_POWER_FLEX\.pdf"),
              "patroon": r"Bijdrage groene stroom en WKK.{0,160}?Vlaanderen (\d,\d{2})(?!\d)", "incl": True},
    "mega": {"naam": "Mega", "pagina": "https://www.mega.be/nl/energie/tariefkaarten",
             "urls": lambda m: _van_pagina("https://www.mega.be/nl/energie/tariefkaarten",
                                           rf"Mega-NL-EL-B2C-VL-{m:%m%Y}-[^/]*\.pdf"),
             "patroon": r"Bijdrage groene stroom en WKK.{0,400}?Vlaanderen (\d[.,]\d{2,4})", "incl": True},
    "ebem": {"naam": "Ebem", "pagina": "https://www.ebem.be/tarieven/tarieven/",
             "urls": lambda m: _van_pagina("https://www.ebem.be/tarieven/tarieven/", rf"tariefkaart-elek-{m:%m-%Y}[^/]*\.pdf"),
             "patroon": r"Bijdrage groene stroom: ([\d,]+) c€/kWh Bijdrage WKK: ([\d,]+) c€/kWh", "incl": False},
    "ecopower": {"naam": "Ecopower", "pagina": "https://ecopower.be/groene-stroom/archief-tariefkaarten",
                 "urls": lambda m: _van_pagina("https://ecopower.be/groene-stroom/archief-tariefkaarten",
                                               rf"/{m:%Y%m}_gbs_tariefkaart\.pdf"),
                 "patroon": r"Kost GSC ([\d,]+) euro/kWh Kost WKK ([\d,]+) euro/kWh", "incl": False, "schaal": 100},
    "engie": {"naam": "Engie", "pagina": "https://www.engie.be/nl/energie/elektriciteit-gas/prijzen-voorwaarden/"},
    "luminus": {"naam": "Luminus", "pagina": "https://www.luminus.be/nl"},
    "totalenergies": {"naam": "TotalEnergies",
                      "pagina": "https://totalenergies.be/nl/particulieren/elektriciteit-en-aardgas/overzicht-tariefkaarten"},
    "bolt": {"naam": "Bolt", "pagina": "https://www.boltenergie.be/nl/prijzen"},
    "energiebe": {"naam": "Energie.be", "pagina": "https://www.energie.be/nl/tariff-cards"},
    "octa": {"naam": "Octa+", "pagina": "https://www.octaplus.be/nl"},
    "dats24": {"naam": "DATS 24", "pagina": "https://dats24.be/nl"},
    "frank": {"naam": "Frank Energie", "pagina": "https://www.frankenergie.be/nl"},
    "ander": {"naam": "Andere leverancier", "pagina": None},
}


def leverancier(cfg):
    """Het id van de leverancier; bij installaties van vóór 1.6 afgeleid uit het vrije tekstveld. '' = onbekend."""
    i = ec.cfg_str(cfg, "tarief", "leverancier_id")
    if i in LEVERANCIERS:
        return i
    tekst = re.sub(r"[^a-z0-9]", "", ec.cfg_str(cfg, "tarief", "leverancier").lower())
    for k, w in LEVERANCIERS.items():
        if k != "ander" and tekst.startswith(re.sub(r"[^a-z0-9]", "", w["naam"].lower())):
            return k
    return ""


def automatisch(lev):
    return "urls" in LEVERANCIERS.get(lev, {})


def parse_kaart(lev, tekst, maand):
    """Groenestroom + WKK samen, in EUR/kWh excl. btw, uit de tekst van een tariefkaart van die maand."""
    x = " ".join(tekst.split())
    if not re.search(rf"\b{MAANDEN[maand.month - 1]} {maand.year}\b|\b{maand:%m/%Y}\b", x, re.I):
        raise ValueError(f"dit is niet de kaart van {maand:%m/%Y}")
    w = LEVERANCIERS[lev]
    m = re.search(w["patroon"], x)
    if not m:
        raise ValueError("groenestroom en WKK niet gevonden op de kaart")
    cent = sum(_getal(g) for g in m.groups()) * w.get("schaal", 1)
    if not 0.3 <= cent <= 5:
        raise ValueError(f"groenestroom + WKK = {cent} c€/kWh: niet geloofwaardig")
    return round(cent / 100 / (1.06 if w["incl"] else 1), 7)


def _pdf_tekst(data):
    if not data.startswith(b"%PDF"):
        raise ValueError("geen PDF")
    with tempfile.NamedTemporaryFile(suffix=".pdf") as f:
        f.write(data)
        f.flush()
        return subprocess.run(["pdftotext", "-layout", f.name, "-"], capture_output=True, check=True,
                              timeout=60).stdout.decode("utf-8", "replace")


def _kaart_pad():
    return os.path.join(_DATA, "tariefkaart.json")


def laatste_kaart(lev):
    try:
        with open(_kaart_pad(), encoding="utf-8") as f:
            k = json.load(f)
        if k["leverancier"] != lev or not 0.003 <= float(k["cert_eur_kwh"]) <= 0.05:
            return None
        k["vanaf"] = date.fromisoformat(k["maand"] + "-01")
        return k
    except (OSError, ValueError, KeyError, TypeError):
        return None


def haal_kaart(lev, vandaag):
    """Lees de kaart van deze maand (of anders de vorige). True = nieuw gelezen; fout = uitzondering."""
    deze = vandaag.replace(day=1)
    gekend = laatste_kaart(lev)
    fout = None
    for m in (deze, (deze - timedelta(days=1)).replace(day=1)):
        if gekend and gekend["vanaf"] >= m:
            return False
        for url in LEVERANCIERS[lev]["urls"](m)[:6]:
            try:
                cert = parse_kaart(lev, _pdf_tekst(_haal(url)), m)
            except FileNotFoundError:
                raise RuntimeError("het hulpprogramma pdftotext ontbreekt (pakket poppler-utils)")
            except (OSError, ValueError, subprocess.SubprocessError) as e:
                fout = e
                continue
            os.makedirs(_DATA, exist_ok=True)
            ec._schrijf_atomair(_kaart_pad(), json.dumps(
                {"leverancier": lev, "maand": f"{m:%Y-%m}", "cert_eur_kwh": cert, "url": url}, indent=1), 0o644)
            return True
    raise RuntimeError(f"geen leesbare tariefkaart gevonden ({fout or 'geen link'})")


# ---------- voorstel: wat verandert er? ----------

def _genegeerd(cfg):
    return set(ec.cfg_str(cfg, "tariefcontrole", "genegeerd").split())


def _gelijk(a, b, groep):
    if groep == "heffing":                # energiebijdrage en accijns zijn soms als één bedrag ingevuld
        return abs(sum(a[k] for k in HEFFING) - sum(b[k] for k in HEFFING)) < 0.00001
    return all(abs(a[k] - b[k]) <= max(0.001 * abs(b[k]), 1e-7) for k in b)


def _nl(d):
    return d.strftime("%d/%m/%Y")


def voorstellen(cfg, vandaag):
    """Nieuwe tarieven die de gebruiker nog niet bevestigde of negeerde, oudste eerst."""
    if ec.cfg_str(cfg, "tarief", "land", "BE") != "BE" or not ec.cfg_bool(cfg, "tariefcontrole", "automatisch", True):
        return []
    grens = vandaag + timedelta(days=VOORUIT_DAGEN)
    b, lijst = basis(cfg), list(periodes(cfg))
    start = _op(b, lijst, vandaag)
    reeksen = {}
    # De beschermde klant (sociaal tarief) betaalt een andere accijns: daar blijven we af.
    if sum(start[k] for k in HEFFING) > 0.005:
        reeksen["heffing"] = [(d, dict(zip(HEFFING, w)), ng.HEFFINGEN_BRON) for d, *w in ng.HEFFINGEN_PERIODEN]
    gebied = ec.cfg_str(cfg, "tarief", "netgebied")
    vlaams = ec.cfg_str(cfg, "tarief", "gewest", "VL") == "VL"
    if vlaams and gebied in ng.NETGEBIEDEN and start["distributie_eur_kwh"] > 0:
        r = []
        for jaar in range(min(ng.NETTARIEVEN), vandaag.year + 2):
            t = nettarieven(jaar)
            if t:
                r.append((date(jaar, 1, 1), {k: t[gebied][k] for k in NET},
                          f"officiële tarieven {jaar} van {ng.NETGEBIEDEN[gebied]['naam']}"))
        reeksen["net"] = r
    werk = []
    for groep, r in reeksen.items():
        for i in range(1, len(r)):
            vanaf, nieuw, bron = r[i]
            if vanaf <= grens:
                laatste = i + 1 >= len(r) or r[i + 1][0] > vandaag
                werk.append((vanaf, groep, nieuw, bron, None if laatste else r[i - 1][1]))
    lev = leverancier(cfg)
    kaart = laatste_kaart(lev) if vlaams and automatisch(lev) else None
    if kaart and sum(start[k] for k in CERT) > 0:
        wkk = min(start["wkk_eur_kwh"], kaart["cert_eur_kwh"])
        # Kleine maandelijkse schommelingen niet melden; bij de jaarwissel wel elk echt verschil.
        marge = 0.0001 if kaart["vanaf"].month == 1 else 0.0005
        if abs(sum(start[k] for k in CERT) - kaart["cert_eur_kwh"]) > marge:
            werk.append((kaart["vanaf"], "cert", {"groenestroom_eur_kwh": round(kaart["cert_eur_kwh"] - wkk, 7),
                                                 "wkk_eur_kwh": wkk},
                         f"tariefkaart {LEVERANCIERS[lev]['naam']} {kaart['vanaf']:%m/%Y}", None))
    uit, negeer = [], _genegeerd(cfg)
    for vanaf, groep, nieuw, bron, vorige in sorted(werk, key=lambda x: (x[0], x[1])):
        ident = f"{groep}:{vanaf.isoformat()}"
        nu = _op(b, lijst, vanaf)
        if ident in negeer or _gelijk(nu, nieuw, groep):
            continue
        # Een voorbije periode enkel aanvullen als de gebruiker toen de vorige officiële waarde had: anders
        # begon de installatie later of rekent iemand bewust met een eigen waarde.
        if vorige is not None and not _gelijk(nu, vorige, groep):
            continue
        lijst = sorted(lijst + [(vanaf, nieuw)], key=lambda x: x[0])
        uit.append({"id": ident, "vanaf": vanaf.isoformat(), "vanaf_nl": _nl(vanaf), "bron": bron, "nieuw": nieuw,
                    "regels": [{"naam": LABELS[k][0], "eenheid": LABELS[k][2],
                                "oud": ec.komma(nu[k] * LABELS[k][1], LABELS[k][3]),
                                "nieuw": ec.komma(nieuw[k] * LABELS[k][1], LABELS[k][3])}
                               for k in nieuw if abs(nu[k] - nieuw[k]) > 1e-9]})
    return uit


def herinnering(cfg, vandaag):
    """Vraag om de tariefkaart zelf na te kijken (rond nieuwjaar), als dat niet automatisch lukt. None = niet nodig."""
    if (ec.cfg_str(cfg, "tarief", "land", "BE") != "BE" or not ec.cfg_bool(cfg, "tariefcontrole", "automatisch", True)
            or sum(basis(cfg).values()) <= 0):
        return None
    if vandaag >= date(vandaag.year, 12, 15):
        jaar = vandaag.year + 1
    elif vandaag.month <= 2:
        jaar = vandaag.year
    else:
        return None
    if ec.cfg_int(cfg, "tariefcontrole", "nagekeken_jaar", 0) >= jaar:
        return None
    vlaams = ec.cfg_str(cfg, "tarief", "gewest", "VL") == "VL"
    lev = leverancier(cfg)
    if vlaams and automatisch(lev):
        k = laatste_kaart(lev)
        if (k and k["vanaf"].year >= jaar) or vandaag < date(jaar, 1, 10):
            return None
    naam = LEVERANCIERS[lev]["naam"] if lev and lev != "ander" else "je leverancier"
    wat = "groenestroom, WKK en de vaste vergoeding" if vlaams else "de netkosten, certificaten en de vaste vergoeding"
    return {"jaar": jaar, "pagina": LEVERANCIERS[lev]["pagina"] if lev else None, "naam": naam,
            "tekst": f"Nieuw jaar, nieuwe tarieven: kijk op de tariefkaart van januari {jaar} van {naam} (of op je "
                     f"eerste factuur) of {wat} nog kloppen met wat hieronder staat. Pas aan wat anders is."}


def onbekend_jaar(cfg, vandaag):
    """Zijn de nettarieven van dit jaar nergens te vinden? (dan rekent het systeem met die van vorig jaar)"""
    return (ec.cfg_str(cfg, "tarief", "netgebied") in ng.NETGEBIEDEN
            and ec.cfg_str(cfg, "tarief", "gewest", "VL") == "VL" and not nettarieven(vandaag.year))


# ---------- toepassen ----------

def _tekst(x):
    return f"{x:.7f}".rstrip("0").rstrip(".") or "0"


def pas_toe(cfgpad, ids, vandaag):
    """Bevestig voorstellen. De bedragen komen altijd uit de eigen berekening, nooit uit de browser."""
    cfg = ec.laad_config(cfgpad)
    gekozen = [v for v in voorstellen(cfg, vandaag) if v["id"] in ids]
    z = {}
    for v in gekozen:
        s = sectie(date.fromisoformat(v["vanaf"]))
        z.update({(s, k): _tekst(x) for k, x in v["nieuw"].items()})
        z[(s, "bron_" + v["id"].split(":")[0])] = v["bron"]
    if z:
        ec.zet_config(cfgpad, z)
    return len(gekozen)


def negeer(cfgpad, ids, vandaag):
    cfg = ec.laad_config(cfgpad)
    geldige = {v["id"] for v in voorstellen(cfg, vandaag)} & set(ids)
    if geldige:
        ec.zet_config(cfgpad, {("tariefcontrole", "genegeerd"): " ".join(sorted(_genegeerd(cfg) | geldige))})
    return len(geldige)


def nagekeken(cfgpad, vandaag):
    h = herinnering(ec.laad_config(cfgpad), vandaag)
    if h:
        ec.zet_config(cfgpad, {("tariefcontrole", "nagekeken_jaar"): str(h["jaar"])})
    return bool(h)


def dagelijks(cfgpad, vandaag, altijd=False):
    """Eén keer per dag (met het dagrapport), of op vraag: nieuwe tarieven zoeken. Geeft meldingen terug."""
    cfg = ec.laad_config(cfgpad)
    if ec.cfg_str(cfg, "tarief", "land", "BE") != "BE" or not (
            altijd or ec.cfg_bool(cfg, "tariefcontrole", "automatisch", True)):
        return []
    uit = []
    vlaams = ec.cfg_str(cfg, "tarief", "gewest", "VL") == "VL"
    if vlaams and ec.cfg_str(cfg, "tarief", "netgebied") in ng.NETGEBIEDEN:
        for jaar in [vandaag.year] + ([vandaag.year + 1] if vandaag.month >= 11 else []):
            if nettarieven(jaar):
                continue
            try:
                gevonden = haal_nettarieven(jaar)
                uit.append(f"nettarieven {jaar}: " + ("gevonden" if gevonden else "nog niet gepubliceerd"))
            except Exception as e:
                uit.append(f"nettarieven {jaar}: niet gelezen ({e})")
    lev = leverancier(cfg)
    if vlaams and automatisch(lev):
        naam = LEVERANCIERS[lev]["naam"]
        try:
            haal_kaart(lev, vandaag)
            uit.append(f"tariefkaart {naam}: gelezen, {laatste_kaart(lev)['vanaf']:%m/%Y}")
        except Exception as e:
            uit.append(f"tariefkaart {naam}: niet gelezen ({e})")
    return uit


if __name__ == "__main__":
    for r in dagelijks(sys.argv[1], date.today(), altijd=True):
        print(r)
