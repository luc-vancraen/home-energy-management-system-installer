"""Tests voor tarieven met ingangsdatum en de jaarlijkse controle. Uitvoeren: python3 tests/test_tarieven.py"""
import os
import sys
import tempfile
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src", "app"))
import ems_common as ec  # noqa: E402
import ems_instellingen as ei  # noqa: E402
import ems_kosten as ek  # noqa: E402
import ems_netgebieden as ng  # noqa: E402
import ems_tarieven as et  # noqa: E402

T = tempfile.mkdtemp()
et._DATA = os.path.join(T, "data")
OUD = {"energiebijdrage_eur_kwh": 0.0019261, "accijns_eur_kwh": 0.04748}
NU26 = {"energiebijdrage_eur_kwh": 0, "accijns_eur_kwh": 0.0422}


def maak(heffing=OUD, netgebied="imewo", incl=False, extra="", **tarief):
    f = 1.06 if incl else 1
    n = ng.NETGEBIEDEN[netgebied]
    w = {"land": "BE", "gewest": "VL", "netgebied": netgebied, "bedragen": "incl" if incl else "excl", "soort": "enkel",
         "dag_eur_kwh": 0.12 * f, "btw_procent": 6, "groenestroom_eur_kwh": 0.01074 * f, "wkk_eur_kwh": 0.00392 * f,
         "distributie_eur_kwh": n["distributie_eur_kwh"] * f, "capaciteit_eur_kw_jaar": n["capaciteit_eur_kw_jaar"] * f,
         "databeheer_eur_jaar": 17.85 * f, **{k: v * f for k, v in heffing.items()}, **tarief}
    pad = os.path.join(tempfile.mkdtemp(dir=T), "ems.ini")
    with open(pad, "w") as h:
        h.write("[algemeen]\ntijdzone = Europe/Brussels\n[meter]\nurl = http://x\n[opslag]\ndb_pad = " + pad + ".db\n[tarief]\n"
                + "".join(f"{k} = {v:.7f}\n" if isinstance(v, float) else f"{k} = {v}\n" for k, v in w.items()) + extra)
    return pad


def ids(pad, dag):
    return [v["id"] for v in et.voorstellen(ec.laad_config(pad), dag)]


D22 = date(2026, 12, 22)


def test_bestaande_installatie_krijgt_alle_stappen():
    for incl in (False, True):
        p = maak(incl=incl)
        verwacht = ["heffing:2026-08-01", "heffing:2026-11-01", "heffing:2027-01-01", "net:2027-01-01"]
        assert ids(p, D22) == verwacht, ids(p, D22)
        assert et.pas_toe(p, verwacht, D22) == 4
        c = ec.laad_config(p)
        assert ids(p, D22) == []
        som = lambda d: round(sum(et.geldig(c, d)[k] for k in et.HEFFING), 7)
        assert [som(date(2026, 7, 31)), som(date(2026, 8, 1)), som(date(2026, 10, 31)), som(date(2026, 11, 1)),
                som(date(2026, 12, 31)), som(date(2027, 1, 1))] == [0.0494061, 0.046, 0.046, 0.0422, 0.0422, 0.0392]
        assert abs(ek.contract(c, date(2026, 12, 31))["capaciteit"] - 54.2009816) < 1e-5
        assert abs(ek.contract(c, date(2027, 1, 1))["capaciteit"] - 57.5618378) < 1e-5


def test_nieuwe_installatie_geen_oude_stappen():
    p = maak(NU26)
    assert ids(p, D22) == ["heffing:2027-01-01", "net:2027-01-01"]


def test_te_vroeg_nog_geen_2027():
    sinds_augustus = maak({"energiebijdrage_eur_kwh": 0, "accijns_eur_kwh": 0.046})
    assert ids(sinds_augustus, date(2026, 8, 20)) == []
    assert ids(sinds_augustus, date(2026, 10, 15)) == ["heffing:2026-11-01"]


def test_eigen_waarden_en_sociaal_tarief():
    assert ids(maak({"energiebijdrage_eur_kwh": 0, "accijns_eur_kwh": 0.001}), D22) == ["net:2027-01-01"]
    p = maak(NU26, land="NL")
    assert ids(p, D22) == []
    assert ids(maak(NU26, extra="[tariefcontrole]\nautomatisch = nee\n"), D22) == []


def test_negeren():
    p = maak(NU26)
    assert et.negeer(p, ["net:2027-01-01", "onzin"], D22) == 1
    assert ids(p, D22) == ["heffing:2027-01-01"]
    assert et.pas_toe(p, ["net:2027-01-01"], D22) == 0


def test_kosten_per_dag_volgen_de_datum():
    p = maak()
    et.pas_toe(p, ids(p, D22), D22)
    zonder, met = ec.laad_config(maak()), ec.laad_config(p)
    db = ec.open_db(p + ".db")
    tz = ec.tijdzone(met)
    kol = [r[1] for r in db.execute("PRAGMA table_info(metingen)")]
    t, kwh = datetime(2026, 7, 14, 22, tzinfo=timezone.utc), 1000.0
    assert "import_kwh" in kol
    for start in (datetime(2026, 7, 14, 22, tzinfo=timezone.utc), datetime(2027, 1, 9, 23, tzinfo=timezone.utc)):
        for i in range(0, 25):
            db.execute("INSERT INTO metingen(ts, vermogen_w, import_kwh, export_kwh) VALUES(?,?,?,?)",
                       (ec.iso(start + timedelta(hours=i)), 1000, kwh, 0))
            kwh += 1
    db.commit()
    a, b = date(2026, 7, 15), date(2027, 1, 10)
    assert ek.kosten_dag(db, a, tz, met) == ek.kosten_dag(db, a, tz, zonder)     # verleden blijft gelijk
    ka, kb = ek.kosten_dag(db, b, tz, zonder), ek.kosten_dag(db, b, tz, met)
    kwh_b = kb["afname_kwh"]
    assert kwh_b > 20
    verschil = kwh_b * (0.0554341 - 0.0522864 + 0.0392 - 0.0494061) + 2.5 * (57.5618378 - 54.2009816) / 365 + 0.63 / 365
    assert abs((kb["subtotaal_eur"] - ka["subtotaal_eur"]) - verschil) < 0.001


def test_pagina_opslaan_raakt_verleden_niet():
    echt = ei._vandaag
    ei._vandaag = lambda cfg: date(2027, 2, 1)
    try:
        for incl in (False, True):
            p = maak(incl=incl)
            et.pas_toe(p, ids(p, D22), D22)
            c = ec.laad_config(p)
            voor = {d: et.geldig(c, d) for d in (date(2026, 7, 1), date(2026, 9, 1), date(2027, 2, 1))}
            w = ei._tarief_waarden(c)
            r = ei.opslaan("tarief", w, c, p, p + ".db")
            assert r["ok"], r
            c = ec.laad_config(p)
            for d, x in voor.items():
                for k in x:
                    assert abs(et.geldig(c, d)[k] - x[k]) < 2e-5 * max(1, abs(x[k])), (incl, d, k, x[k], et.geldig(c, d)[k])
            w = ei._tarief_waarden(c)
            w["databeheer"] = "20"
            assert ei.opslaan("tarief", w, c, p, p + ".db")["ok"]
            c = ec.laad_config(p)
            assert abs(et.geldig(c, date(2026, 7, 1))["databeheer_eur_jaar"] - 17.85) < 1e-4
            assert abs(et.geldig(c, date(2027, 2, 1))["databeheer_eur_jaar"] - (20 / 1.06 if incl else 20)) < 1e-4
    finally:
        ei._vandaag = echt


def test_kaart():
    dec = date(2026, 12, 1)
    ev = "Tariefkaart december 2026 Kosten GSC en WKC geldig voor 1,554 €cent/kWh"
    assert et.parse_kaart("energyvision", ev, dec) == 0.0146604
    eco = "Tariefkaart december 2026 Kost GSC 0,011 euro/kWh Kost WKK 0,00392 euro/kWh"
    assert et.parse_kaart("ecopower", eco, dec) == 0.01492
    for lev, t, m in (("energyvision", ev, date(2027, 1, 1)), ("energyvision", ev.replace("1,554", "155,4"), dec),
                      ("energyvision", "Tariefkaart december 2026", dec)):
        try:
            et.parse_kaart(lev, t, m)
            raise AssertionError("had geweigerd moeten worden")
        except ValueError:
            pass


def test_kaart_voorstel_en_herinnering():
    os.makedirs(et._DATA, exist_ok=True)
    kaart = lambda maand, x, lev="mega": open(et._kaart_pad(), "w").write(
        '{"leverancier": "%s", "maand": "%s", "cert_eur_kwh": %s, "url": "u"}' % (lev, maand, x))
    p = maak(ng.heffingen_op(date(2027, 1, 1)), leverancier_id="mega")
    et.pas_toe(p, ids(p, date(2027, 1, 12)), date(2027, 1, 12))
    h = lambda d: et.herinnering(ec.laad_config(p), d)
    try:
        assert h(date(2026, 12, 20)) is None and h(date(2027, 1, 12))["jaar"] == 2027
        kaart("2027-01", 0.0150)
        assert h(date(2027, 1, 12)) is None
        assert ids(p, date(2027, 1, 12)) == ["cert:2027-01-01"]
        et.pas_toe(p, ["cert:2027-01-01"], date(2027, 1, 12))
        g = et.geldig(ec.laad_config(p), date(2027, 1, 12))
        assert abs(g["groenestroom_eur_kwh"] + g["wkk_eur_kwh"] - 0.0150) < 1e-7 and ids(p, date(2027, 1, 12)) == []
        kaart("2027-03", 0.0153)
        assert ids(p, date(2027, 3, 12)) == []          # kleine maandelijkse schommeling
        kaart("2027-03", 0.0170)
        assert ids(p, date(2027, 3, 12)) == ["cert:2027-03-01"]
    finally:
        os.remove(et._kaart_pad())
    p = maak(NU26, leverancier="Luminus Comfy")
    assert et.leverancier(ec.laad_config(p)) == "luminus"
    assert et.herinnering(ec.laad_config(p), D22)["pagina"].startswith("https://www.luminus.be")
    assert et.nagekeken(p, D22) and et.herinnering(ec.laad_config(p), D22) is None
    assert et.herinnering(ec.laad_config(p), date(2027, 12, 20))["jaar"] == 2028


def test_contract_met_ingangsdatum():
    echt = ei._vandaag
    ei._vandaag = lambda cfg: D22
    try:
        for incl in (False, True):
            f = 1.06 if incl else 1
            p = maak(incl=incl, soort="blok", blok_kwh_jaar=1000, blok_eur_kwh=0.09 * f, vast_eur_jaar=50.0 * f,
                     leverancier_id="mega", injectie_soort="vast", injectie_eur_kwh=0.035)
            c = ec.laad_config(p)
            jul, nov, dec = date(2026, 7, 1), date(2026, 11, 30), date(2026, 12, 1)
            voor = {d: ek.contract(c, d) for d in (jul, nov)}
            w = ei._tarief_waarden(c)
            assert w["contract_vanaf"] == ""
            w.update(contract_vanaf="1/12/2026", soort="enkel", dag=f"{16 * f:.4f}", vast=f"{70 * f:.4f}",
                     inj_soort="formule", inj_factor="0,6", inj_toeslag="-15", inj_min="1", leverancier="Vast 5 jaar")
            assert ei.opslaan("tarief", w, c, p, p + ".db")["ok"]
            for bedragen in (None, "incl", "excl"):               # opnieuw opslaan, en wisselen van notatie
                c = ec.laad_config(p)
                for d, x in voor.items():
                    n = ek.contract(c, d)
                    for k in ("soort", "blok_prijs", "vast_jaar", "inj_soort", "inj_vast", "net_kwh"):
                        assert n[k] == x[k] or abs(n[k] - x[k]) < 2e-4, (incl, bedragen, d, k, n[k], x[k])
                n = ek.contract(c, dec)
                assert n["soort"] == "enkel" and abs(n["dag"] - 0.16) < 1e-6 and n["inj_soort"] == "formule"
                assert abs(n["vast_jaar"] - 87.85) < 2e-4 and n["inj_min"] == 0.01
                w = ei._tarief_waarden(c)
                assert w["contract_vanaf"] == "01/12/2026" and w["leverancier"] == "Vast 5 jaar"
                if bedragen and bedragen != w["bedragen"]:
                    g = 1.06 if bedragen == "incl" else 1 / 1.06
                    for k in ("dag", "nacht", "vast", "blok_prijs", "toeslag", *ei._NET_VELDEN):
                        if w[k]:
                            w[k] = f"{float(w[k].replace(',', '.')) * g:.6f}"
                    w["bedragen"] = bedragen
                assert ei.opslaan("tarief", w, c, p, p + ".db")["ok"]
            c = ec.laad_config(p)
            w = ei._tarief_waarden(c)
            for fout in ("", "31/02/2027", "01/11/2026", "01/01/2030", "morgen"):
                try:
                    r = ei.opslaan("tarief", {**w, "contract_vanaf": fout}, c, p, p + ".db")
                    assert not r["ok"], fout
                except ei.Fout:
                    pass
            assert ei.opslaan("tarief", {**w, "contract_vanaf": "01/03/2027", "dag": "20"}, c, p, p + ".db")["ok"]
            c = ec.laad_config(p)
            assert abs(ek.contract(c, date(2027, 2, 28))["dag"] - 0.16) < 1e-6
            assert ek.contract(c, date(2027, 3, 1))["dag"] > 0.18
    finally:
        ei._vandaag = echt


def test_later_jaar_uit_bestand():
    import json
    os.makedirs(et._DATA, exist_ok=True)
    t = {g: {k: round(w[k] * 1.05, 7) for k in et.NET} for g, w in ng.NETGEBIEDEN_2027.items()}
    p = maak(ng.heffingen_op(date(2027, 12, 1)), **ng.NETGEBIEDEN_2027["imewo"])
    d = date(2027, 12, 1)
    assert ids(p, d) == ["heffing:2028-01-01"], ids(p, d)
    json.dump({"netgebieden": t}, open(et._bestand(2028), "w"))
    try:
        assert ids(p, d) == ["heffing:2028-01-01", "net:2028-01-01"], ids(p, d)
        t["west"]["capaciteit_eur_kw_jaar"] = 6000
        json.dump({"netgebieden": t}, open(et._bestand(2028), "w"))
        assert et.nettarieven(2028) is None
        assert et.onbekend_jaar(ec.laad_config(p), date(2028, 1, 2))
    finally:
        os.remove(et._bestand(2028))


if __name__ == "__main__":
    fout = 0
    for n, f in sorted(globals().items()):
        if n.startswith("test_"):
            try:
                f()
                print("ok  ", n)
            except Exception:
                import traceback
                fout += 1
                print("FOUT", n)
                traceback.print_exc()
    sys.exit(1 if fout else 0)
