"""ems_meetstop - mail als er een tijd geen metingen binnenkomen, en als ze hervatten.

Gebruikt door ems_meterd. Twee gevallen:
- de meter antwoordt niet (netwerk weg, dongle uit, ...): na [mail] meetstop_minuten (standaard 15) een mail
  "geen metingen sinds ..."; lukt die niet (vaak is het netwerk zelf weg), dan opnieuw elke 5 minuten;
- het meetsysteem draaide niet (pc uit, herstart): bij de eerste meting daarna blijkt de laatste meting oud.
Zodra er weer gemeten wordt, volgt een mail met de onderbreking (van ... tot ..., duur, oorzaak). Mails worden in
een aparte thread verstuurd, zodat het meten nooit wacht; wat niet lukt, wordt tot 24 uur lang opnieuw geprobeerd.
"""
import threading
import time
from datetime import timedelta

import ems_common as ec

HERPOGING_S = 300
MAX_LEEFTIJD_S = 86400


def _duur(td):
    m = int(td.total_seconds() // 60)
    d, rest = divmod(m, 1440)
    u, m = divmod(rest, 60)
    if d:
        return f"{d} d {u} u"
    return f"{u} u {m:02d} min" if u else f"{m} min"


class Meetstop:
    """stuur(onderwerp, tekst) verstuurt een mail en gooit een uitzondering als het niet lukt."""

    def __init__(self, laatste_ok, minuten, stuur, tz, klok=time.monotonic):
        self.laatste_ok = laatste_ok          # UTC-tijd van de laatste geslaagde meting (of None)
        self.drempel = timedelta(minutes=minuten) if minuten and minuten > 0 else None
        self.stuur, self.tz, self.klok = stuur, tz, klok
        self.fout = None
        self.alarm = False                    # alarm-mail voor deze onderbreking al verstuurd (of in de wachtrij)
        self.wachtrij = []                    # [onderwerp, tekst, volgende_poging, aangemaakt]
        self.slot = threading.Lock()
        self.bezig = False

    def _t(self, t):
        return t.astimezone(self.tz).strftime("%d/%m/%Y %H:%M")

    def _in_wachtrij(self, onderwerp, tekst):
        with self.slot:
            self.wachtrij.append([onderwerp, tekst, 0.0, self.klok()])

    def fout_gemeld(self, nu, fout):
        """Een meting mislukte."""
        self.fout = str(fout)
        if self.drempel is None or self.laatste_ok is None or self.alarm:
            return
        if nu - self.laatste_ok >= self.drempel:
            self.alarm = True
            self._in_wachtrij(
                f"HEMS: geen metingen sinds {self._t(self.laatste_ok)}",
                f"Het meetsysteem krijgt sinds {self._t(self.laatste_ok)} ({_duur(nu - self.laatste_ok)}) geen "
                f"metingen meer van de meter.\n\nFoutmelding: {self.fout}\n\n"
                "Mogelijke oorzaken: het netwerk van deze pc is weg (kabel of wifi), de meter-dongle is uit of kreeg "
                "een ander adres, of de router herstart. Je krijgt een mail zodra er weer gemeten wordt.\n")

    def ok(self, nu):
        """Een meting lukte."""
        if self.drempel is not None and self.laatste_ok is not None and nu - self.laatste_ok >= self.drempel:
            van = self.laatste_ok
            oorzaak = (f"de meter antwoordde niet ({self.fout})" if self.fout else
                       "onbekend: het meetsysteem draaide niet (de pc stond uit, sliep of herstartte)")
            self._in_wachtrij(
                f"HEMS: metingen hervat na {_duur(nu - van)} onderbreking",
                f"Er werd niet gemeten van {self._t(van)} tot {self._t(nu)} ({_duur(nu - van)}).\n"
                f"Oorzaak: {oorzaak}.\n\n"
                "Wat in die periode verbruikt werd, telt niet mee in de dagtotalen en grafieken (onbekend wanneer); "
                "die dagen staan als 'onvolledig gemeten'.\n")
        self.laatste_ok = nu
        self.fout = None
        self.alarm = False

    def verstuur(self):
        """Verstuurt wat klaar staat, in een aparte thread (aanroepen in de meetlus)."""
        with self.slot:
            if self.bezig or not self.wachtrij:
                return
            nu = self.klok()
            self.wachtrij = [m for m in self.wachtrij if nu - m[3] < MAX_LEEFTIJD_S]
            klaar = [m for m in self.wachtrij if m[2] <= nu]
            if not klaar:
                return
            self.bezig = True
        threading.Thread(target=self._verstuur, args=(klaar,), daemon=True).start()

    def _verstuur(self, klaar):
        try:
            for m in klaar:
                try:
                    self.stuur(m[0], m[1])
                    with self.slot:
                        self.wachtrij.remove(m)
                    print(f"{ec.iso(ec.utc_nu())} melding gemaild: {m[0]}")
                except Exception as e:
                    m[2] = self.klok() + HERPOGING_S
                    print(f"{ec.iso(ec.utc_nu())} melding nog niet gemaild ({e}); opnieuw over 5 min: {m[0]}")
        finally:
            with self.slot:
                self.bezig = False
