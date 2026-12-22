#!/usr/bin/env python3
"""Tests voor de meetlus (1.6.2): trage meter, teken van leven, bezette databank. Geen echte meter nodig.

Gebruik: python3 -B tests/test_meterd.py
"""
import json, os, socket, sqlite3, sys, tempfile, threading, time, types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src" / "app"))
import ems_meterd as M  # noqa: E402

GOED = json.dumps({"active_power_w": 321, "total_power_import_t1_kwh": 1.5}).encode()


def server(gedrag):
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    s.listen(5)

    def lus():
        while True:
            c, _ = s.accept()
            try:
                c.recv(999)
                gedrag(c)
            except OSError:
                pass
            c.close()
    threading.Thread(target=lus, daemon=True).start()
    return f"http://127.0.0.1:{s.getsockname()[1]}/api/v1/data"


def druppel(kop):
    def f(c):
        c.sendall(kop)
        while True:
            c.sendall(b"a")
            time.sleep(0.2)
    return f


def antwoord(c):
    c.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n" % len(GOED) + GOED)


def lus(regels):
    d = tempfile.mkdtemp()
    os.mkdir(d + "/config")
    ini = d + "/config/ems.ini"
    Path(ini).write_text(regels)
    return M.Meetlus(1, types.SimpleNamespace(config=ini, demo=False))


def _afgebroken(url):
    t0 = time.monotonic()
    try:
        M.lees_meter(url, max_s=1)
    except TimeoutError as e:
        assert "te traag" in str(e)
        assert time.monotonic() - t0 < 2, "te laat afgebroken"
        return
    raise AssertionError("niet afgebroken")


def test_gewone_meting():
    n = threading.active_count()
    assert M.lees_meter(server(antwoord))["active_power_w"] == 321
    time.sleep(0.1)
    assert threading.active_count() <= n + 1, "timer blijft hangen"      # +1 = de testserver


def test_trage_inhoud_met_lengte():
    _afgebroken(server(druppel(b"HTTP/1.1 200 OK\r\nContent-Length: 9999\r\n\r\n")))


def test_trage_inhoud_zonder_lengte():
    _afgebroken(server(druppel(b"HTTP/1.0 200 OK\r\n\r\n")))


def test_trage_koppen():
    _afgebroken(server(druppel(b"HTTP/1.1 200 OK\r\nX-Traag: ")))


def test_meter_weg_blijft_gewone_fout():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    poort = s.getsockname()[1]
    s.close()
    try:
        M.lees_meter(f"http://127.0.0.1:{poort}/")
    except TimeoutError:
        raise AssertionError("verkeerde melding")
    except OSError:
        return
    raise AssertionError("geen fout")


def test_trage_meter_telt_als_mislukt_en_meldt_meetstop():
    gemeld = []
    l = lus(f"[meter]\ndemo = nee\nurl = {server(druppel(b'HTTP/1.1 200 OK' + bytes([13, 10]) + b'X: '))}\n")
    l.meetstop = types.SimpleNamespace(fout_gemeld=lambda t, e: gemeld.append(str(e)), verstuur=lambda: None)
    oud, M.MAX_METING_S = M.MAX_METING_S, 1
    try:
        l.stap()
    finally:
        M.MAX_METING_S = oud
        l.sluit()
    assert l.mislukt == 1 and "te traag" in gemeld[0]


def test_bezette_databank_kost_een_meting():
    l = lus("[meter]\ndemo = ja\ninterval_seconden = 1\n")
    l.stap()
    l.db.execute("PRAGMA busy_timeout=200")
    c = sqlite3.connect(l.db_pad, isolation_level=None)
    c.execute("begin immediate")
    l.stap()
    assert l.mislukt == 1
    c.execute("rollback")
    l.stap()
    assert l.mislukt == 0
    l.sluit()


def test_teken_van_leven():
    pad = os.path.join(tempfile.mkdtemp(), "n")
    s = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
    s.bind(pad)
    s.settimeout(1)
    os.environ["NOTIFY_SOCKET"] = pad
    try:
        M.meld_leven()
        assert s.recv(99) == b"WATCHDOG=1"
        s.close()
        M.meld_leven()          # niemand luistert: geen fout
    finally:
        del os.environ["NOTIFY_SOCKET"]
    M.meld_leven()              # zonder systemd: niets


def test_lang_interval_blijft_leven_melden():
    l = lus("[meter]\ndemo = ja\ninterval_seconden = 7\n")
    l.stap()
    n = []
    t0 = time.monotonic()
    l.wacht(lambda: n.append(1))
    assert 6 <= time.monotonic() - t0 < 8 and len(n) == 2, n
    l.sluit()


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
