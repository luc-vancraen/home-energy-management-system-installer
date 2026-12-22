#!/usr/bin/env python3
"""ems_meterd - leest de digitale meter uit via de lokale API en logt naar SQLite.

Ondersteunt de HomeWizard P1 Meter (lokale API v1: http://<ip>/api/v1/data) en
andere dongles die hetzelfde JSON-formaat teruggeven. In demo-modus ([meter] demo in ems.ini, of --demo) draait hij met
gesimuleerde metingen, bv. om het dashboard te bekijken zonder meter.

Dit programma leest alleen; het schrijft nooit naar een toestel.
"""
import argparse
import http.client
import json
import os
import random
import signal
import socket
import sys
import threading
import time
import urllib.request
from datetime import datetime, timedelta, timezone

import ems_common as ec
import ems_meetstop

_stop = False
MAX_METING_S = 15       # een meting mag in totaal zo lang duren, ook als de meter traag blijft antwoorden
MAX_STIL_S = 120        # zo lang mag de draad van meter 2 stil zijn voor systemd geen teken van leven meer krijgt
_hart = {}              # meternummer -> tijdstip (monotonic) waarop zijn meetlus het laatst iets deed


def _sig(signum, frame):
    global _stop
    _stop = True


def meld_leven():
    """Teken van leven aan systemd (WatchdogSec in de service). Blijft het uit, dan herstart systemd dit programma.
    Zonder systemd doet dit niets; het geeft nooit een fout."""
    adres = os.environ.get("NOTIFY_SOCKET")
    if not adres:
        return
    if adres.startswith("@"):
        adres = "\0" + adres[1:]
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM | socket.SOCK_NONBLOCK) as s:
            s.sendto(b"WATCHDOG=1", adres)
    except OSError:
        pass


def lees_meter(url, timeout=5, max_s=None):
    """Lees de meter. `timeout` geldt per stap; `max_s` (standaard MAX_METING_S) voor de hele meting, want een meter die
    telkens net op tijd een stukje stuurt, zou de meetlus anders eindeloos ophouden."""
    max_s = MAX_METING_S if max_s is None else max_s
    verlopen = threading.Event()
    sockets = []

    class Verbinding(http.client.HTTPConnection):
        def connect(self):
            super().connect()
            sockets.append(self.sock)
            if verlopen.is_set():
                breek_af()

    class Http(urllib.request.HTTPHandler):
        def http_open(self, verzoek):
            return self.do_open(Verbinding, verzoek)

    def breek_af():
        verlopen.set()
        for s in list(sockets):
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    klok = threading.Timer(max_s, breek_af)
    klok.daemon = True
    klok.start()
    try:
        return _lees_meter(urllib.request.build_opener(Http), url, timeout)
    except Exception as e:
        if verlopen.is_set():
            raise TimeoutError(f"de meter antwoordt te traag (meer dan {max_s:g} s), meting afgebroken") from e
        raise
    finally:
        klok.cancel()


def _lees_meter(opener, url, timeout):
    verzoek = urllib.request.Request(url, headers={"User-Agent": "hems-meting/1.0"})
    with opener.open(verzoek, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def hw_naar_rij(d):
    """Zet het JSON-antwoord van een HomeWizard-compatibele dongle om naar een databaserij."""
    def g(k):
        v = d.get(k)
        return float(v) if v is not None else None
    imp = (g("total_power_import_t1_kwh") or 0) + (g("total_power_import_t2_kwh") or 0)
    exp = (g("total_power_export_t1_kwh") or 0) + (g("total_power_export_t2_kwh") or 0)
    piek = d.get("montly_power_peak_w", d.get("monthly_power_peak_w"))
    # gas- en watermeter hangen aan de digitale meter: HomeWizard geeft ze in de lijst "external"
    # (gas ook nog als total_gas_m3). Bij meerdere meters van dezelfde soort: de eerste.
    extern = {}
    for e in d.get("external") or []:
        if isinstance(e, dict) and e.get("type") and e.get("value") is not None and e.get("unit") in ("m3", "m³", None):
            extern.setdefault(e["type"], float(e["value"]))
    gas = g("total_gas_m3")
    if gas is None:
        gas = extern.get("gas_meter")
    return (
        ec.iso(ec.utc_nu()), round(imp, 3), round(exp, 3), g("active_power_w"),
        g("active_power_l1_w"), g("active_power_l2_w"), g("active_power_l3_w"),
        g("active_current_l1_a"), g("active_current_l2_a"), g("active_current_l3_a"),
        g("active_voltage_l1_v"), g("active_voltage_l2_v"), g("active_voltage_l3_v"),
        gas, extern.get("water_meter"),
        g("active_power_average_w"), float(piek) if piek is not None else None,
    )


class DemoMeter:
    """Simuleert een meter: basislast, koelkast, kookpieken en zon overdag."""

    def __init__(self):
        self.import_kwh = 18345.123
        self.export_kwh = 4567.890
        self.t = ec.utc_nu()

    def lees(self):
        nu = ec.utc_nu()
        dt = max((nu - self.t).total_seconds(), 0.5)
        self.t = nu
        uur = (nu + timedelta(hours=1)).hour + nu.minute / 60      # ongeveer Belgische tijd
        vermogen = 250 + 120 * random.random()                      # basislast
        if random.random() < 0.05:
            vermogen += 900 + 600 * random.random()                 # koffiezet/waterkoker
        if 7 <= uur <= 8.5 or 18 <= uur <= 20:
            vermogen += 800 * random.random()                       # koken
        if 9 <= uur <= 17:
            zon = max(0, 2200 * (1 - abs(uur - 13) / 4))            # gesimuleerde zon
            vermogen -= zon * (0.75 + 0.25 * random.random())
        kw = vermogen / 1000 * dt / 3600
        if vermogen >= 0:
            self.import_kwh += kw
        else:
            self.export_kwh -= kw
        return {
            "total_power_import_t1_kwh": self.import_kwh * 0.6,
            "total_power_import_t2_kwh": self.import_kwh * 0.4,
            "total_power_export_t1_kwh": self.export_kwh * 0.6,
            "total_power_export_t2_kwh": self.export_kwh * 0.4,
            "active_power_w": vermogen,
            "active_power_l1_w": vermogen / 3, "active_power_l2_w": vermogen / 3,
            "active_power_l3_w": vermogen / 3,
            "active_current_l1_a": abs(vermogen) / 3 / 230, "active_current_l2_a": abs(vermogen) / 3 / 230,
            "active_current_l3_a": abs(vermogen) / 3 / 230,
            "active_voltage_l1_v": 231.0, "active_voltage_l2_v": 230.2, "active_voltage_l3_v": 229.8,
            "active_power_average_w": None, "montly_power_peak_w": None,
        }


INSERT = ("INSERT OR REPLACE INTO metingen(ts, import_kwh, export_kwh, vermogen_w,"
          " l1_w, l2_w, l3_w, l1_a, l2_a, l3_a, l1_v, l2_v, l3_v, gas_m3, water_m3,"
          " meter_kwartier_w, meter_maandpiek_w) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)")


def eenmalig(url):
    """Lees één meting en toon ze (gebruikt door de installer als eerste test)."""
    d = lees_meter(url)
    rij = hw_naar_rij(d)
    print("Meting van", rij[0], "(UTC):")
    print(f"  Vermogen nu       : {ec.kw_w(rij[3])} ({'afname' if (rij[3] or 0) >= 0 else 'teruglevering'})")
    print(f"  Teller afname     : {ec.komma(rij[1], 3)} kWh")
    print(f"  Teller injectie   : {ec.komma(rij[2], 3)} kWh")
    if rij[4] is not None:
        print(f"  Vermogen per fase : L1 {ec.kw_w(rij[4])} | L2 {ec.kw_w(rij[5])} | L3 {ec.kw_w(rij[6])}")
    if rij[10] is not None:
        print(f"  Spanning per fase : L1 {ec.komma(rij[10])} V | L2 {ec.komma(rij[11])} V | L3 {ec.komma(rij[12])} V")
    if rij[15] is not None:
        # Het lopende kwartier begint op :00, :15, :30, :45; vlak na het begin zegt het gemiddelde nog weinig.
        try:
            t = datetime.fromisoformat(str(rij[0]).replace("Z", "+00:00"))
            bezig = (t.minute % 15) * 60 + t.second
        except ValueError:
            bezig = None
        if bezig is not None and bezig < 120:
            print(f"  Kwartiergemiddelde: {ec.kw_w(rij[15])} (het kwartier is pas {bezig} s bezig: nog niet zinvol)")
        elif bezig is not None:
            print(f"  Kwartiergemiddelde: {ec.kw_w(rij[15])} (lopend kwartier, {bezig // 60} min bezig)")
        else:
            print(f"  Kwartiergemiddelde: {ec.kw_w(rij[15])} (lopend kwartier, door de meter berekend)")
    if rij[16] is not None:
        print(f"  Maandpiek         : {ec.kw_w(rij[16])} (door de meter berekend)")
    ontbrekend = []
    if rij[4] is None:
        ontbrekend.append("vermogen per fase")
    if rij[7] is None:
        ontbrekend.append("stroom per fase")
    if rij[15] is None:
        ontbrekend.append("kwartiergemiddelde en maandpiek (het systeem berekent ze dan zelf)")
    if ontbrekend:
        print("  Niet aanwezig in deze meter:", "; ".join(ontbrekend))


def main():
    try:
        sys.stdout.reconfigure(line_buffering=True)     # meldingen meteen in het logboek (journal)
    except AttributeError:
        pass
    ap = argparse.ArgumentParser(description="HEMS-meterdaemon (alleen lezen)")
    ap.add_argument("--config", required=True, help="pad naar ems.ini")
    ap.add_argument("--demo", action="store_true", help="gesimuleerde metingen forceren (standaard volgt [meter] demo in ems.ini)")
    ap.add_argument("--eenmalig", action="store_true", help="één meting lezen, tonen en stoppen")
    ap.add_argument("--meter", type=int, choices=(1, 2), default=1, help="met --eenmalig: welke meter (standaard 1)")
    args = ap.parse_args()
    cfg = ec.cfg_meter(ec.laad_config(args.config), args.meter)
    is_demo = ec.demo_actief(cfg, args.demo)

    if args.eenmalig:
        if is_demo:
            rij = hw_naar_rij(DemoMeter().lees())
            print("DEMO-meting (geen echte meter):")
            print(f"  Vermogen: {ec.kw_w(rij[3])}")
            return 0
        url = ec.cfg_str(cfg, "meter", "url")
        if not url:
            print(f"FOUT: geen meter-url in de configuratie (sleutel [{'meter' if args.meter == 1 else 'meter2'}] url).",
                  file=sys.stderr)
            return 1
        try:
            eenmalig(url)
            return 0
        except Exception as e:
            print(f"FOUT: de meter antwoordt niet op {url}: {e}", file=sys.stderr)
            return 1

    signal.signal(signal.SIGTERM, _sig)
    signal.signal(signal.SIGINT, _sig)

    # Meter 1 meet in deze draad; een tweede meter ([meter2] in ems.ini) krijgt een eigen draad met een eigen
    # databank. Wordt de tweede meter aan- of uitgezet op de pagina Instellingen, dan volgt dat zonder herstart.
    m2 = None
    lus1 = Meetlus(1, args)

    def leven():
        # Hangt de draad van meter 2, dan ook geen teken van leven: enkel een herstart helpt dan.
        if m2 is None or not m2.is_alive() or time.monotonic() - _hart.get(2, 0) < MAX_STIL_S:
            meld_leven()
    while not _stop:
        leven()
        lus1.stap()
        aan = ec.meter2_aan(lus1.basis)
        if aan and (m2 is None or not m2.is_alive()):
            stop2 = lambda: _stop or not ec.meter2_aan(lus1.basis)          # noqa: E731
            # de meetlus (en dus de databankverbinding) wordt in de eigen draad gemaakt: SQLite vereist dat
            m2 = threading.Thread(target=lambda: Meetlus(2, args).draai(stop2), name="meter2", daemon=True)
            _hart[2] = time.monotonic()
            m2.start()
        lus1.wacht(leven)
    lus1.sluit()
    if m2 is not None:
        m2.join(timeout=15)
    print("ems_meterd gestopt")
    return 0


class Meetlus:
    """Meet één meter: leest de config opnieuw bij een wijziging, schrijft naar de eigen databank, bewaakt meetstops."""

    def __init__(self, nr, args):
        self.nr, self.args = nr, args
        self.mtime = None
        self.cfg = None
        self.db = self.db_pad = self.demo = self.meetstop = None
        self.url, self.interval, self.wacht_gemeld, self.mislukt, self.t0 = "", 10, False, 0, 0.0
        self.label = "" if nr == 1 else f"[{nr}] "
        self._herlees(eerste=True)

    def _log(self, tekst, fout=False):
        print(f"{ec.iso(ec.utc_nu())} {self.label}{tekst}", file=sys.stderr if fout else sys.stdout)

    def _herlees(self, eerste=False):
        m = ec.config_mtime(self.args.config)
        if not eerste and m == self.mtime:
            return
        self.mtime = m
        try:
            basis = ec.laad_config(self.args.config)
        except Exception as e:
            if self.cfg is None:
                raise
            self._log(f"waarschuwing: gewijzigde configuratie onleesbaar, oude blijft: {e}", fout=True)
            return
        if not eerste:
            self._log("configuratie gewijzigd: opnieuw ingelezen")
        self.basis = basis
        self.cfg = ec.cfg_meter(basis, self.nr)
        self.mislukt, self.wacht_gemeld = 0, False
        self._pas_toe()

    def _pas_toe(self):
        cfg, args = self.cfg, self.args
        is_demo = ec.demo_actief(cfg, args.demo)
        self.url = ec.cfg_str(cfg, "meter", "url")
        self.interval = max(ec.cfg_int(cfg, "meter", "interval_seconden", 10), 1)
        if is_demo and self.demo is None:
            self.demo = DemoMeter()
        elif not is_demo:
            self.demo = None
        nieuw_pad = ec.db_pad(args.config, cfg, args.demo)
        if nieuw_pad != self.db_pad:
            if self.db is not None:
                self.db.close()
            self.db = ec.open_db(nieuw_pad)
            self.db_pad = nieuw_pad
        # mail bij een meetstop: enkel met een echte meter en mail aan ([mail] meetstop_minuten, 0 = uit)
        minuten = ec.cfg_int(cfg, "mail", "meetstop_minuten", 15) if ec.cfg_bool(cfg, "mail", "aan", False) else 0
        if self.demo or not self.url or minuten <= 0:
            self.meetstop = None
        else:
            vorige = self.meetstop
            if vorige is None:
                r = self.db.execute("SELECT MAX(ts) FROM metingen").fetchone()
                laatste = ec.parse_iso(r[0]) if r and r[0] else None
            else:
                laatste = vorige.laatste_ok
            naam = ec.meter_naam(self.basis, self.nr) if ec.meter2_aan(self.basis) else ""
            basis = self.basis

            def stuur(o, t):
                if naam:                       # bij twee meters: zeggen welke
                    o, t = f"{o} ({naam})", f"Meter: {naam}\n\n{t}"
                ec.stuur_mail(basis, self.args.config, o, t)
            self.meetstop = ems_meetstop.Meetstop(laatste, minuten, stuur, ec.tijdzone(cfg))
            if vorige is not None:
                self.meetstop.wachtrij, self.meetstop.alarm = vorige.wachtrij, vorige.alarm
        bron = "demo" if self.demo else (self.url or "geen meter-url")
        self._log(f"meten: {bron}, elke {self.interval} s -> {self.db_pad}")

    def stap(self):
        """Eén meting (of wachten op een meter-url)."""
        self.t0 = _hart[self.nr] = time.monotonic()
        self._herlees()
        if not self.demo and not self.url:
            if not self.wacht_gemeld:
                sectie = "[meter] url" if self.nr == 1 else "[meter2] url"
                self._log("geen meter-url en demo = nee: wacht tot er een meter is ingesteld "
                          f"(dashboard -> Instellingen, of {sectie} in ems.ini)", fout=True)
                self.wacht_gemeld = True
        else:
            try:
                d = self.demo.lees() if self.demo else lees_meter(self.url)
                rij = hw_naar_rij(d)
                try:
                    self.db.execute(INSERT, rij)
                    self.db.commit()
                except Exception:
                    self.db.rollback()
                    raise
                if self.mislukt >= 3:
                    self._log(f"meter weer bereikbaar na {self.mislukt} mislukte pogingen")
                self.mislukt = 0
                if self.meetstop:
                    self.meetstop.ok(ec.utc_nu())
                ec.sluit_kwartieren(self.db)
            except Exception as e:
                self.mislukt += 1
                if self.meetstop:
                    self.meetstop.fout_gemeld(ec.utc_nu(), e)
                if self.mislukt in (1, 3, 10) or self.mislukt % 60 == 0:
                    self._log(f"waarschuwing: meting mislukt ({self.mislukt}x op rij): {e}", fout=True)
        if self.meetstop:
            self.meetstop.verstuur()

    def wacht(self, tussendoor=None):
        """Wacht tot de volgende meting, in korte stukken: zo blijft het teken van leven komen bij een lang interval."""
        einde = time.monotonic() + min(self.interval, self.interval - (time.monotonic() - self.t0))
        while not _stop:
            rest = einde - time.monotonic()
            if rest <= 0:
                return
            time.sleep(min(rest, 5))
            _hart[self.nr] = time.monotonic()
            if tussendoor:
                tussendoor()

    def sluit(self):
        if self.db is not None:
            self.db.close()
            self.db = None

    def draai(self, moet_stoppen):
        """Voor de draad van meter 2: meten tot moet_stoppen() waar is."""
        try:
            while not moet_stoppen():
                self.stap()
                self.wacht()
        except Exception as e:
            self._log(f"FOUT: meten gestopt: {e}", fout=True)
        finally:
            self.sluit()
            self._log("meten gestopt")


if __name__ == "__main__":
    sys.exit(main())
