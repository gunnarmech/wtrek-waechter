"""W-Trek-Verfuegbarkeitswaechter (Torres del Paine, 4 Personen, 2. bis 4. Maerz 2027).

Nur lesen: es wird nichts gebucht und nichts mit persoenlichen Daten abgeschickt.
Quellen: Las Torres (HTTP) und Vertice (Playwright, eigener Chrome).

Aufruf:
  python waechter.py            ein Durchlauf (fuer die Windows-Aufgabe)
  python waechter.py --voll     Durchlauf, Vertice immer abfragen
  python waechter.py --status   abfragen und anzeigen, nichts senden, Zustand unveraendert
  python waechter.py --test     genau eine Testnachricht (Push und Mail), Betreff beginnt mit TEST
  python waechter.py --schleife N   Dauerlauf fuer die Cloud: alle 10 Minuten pruefen, N Minuten lang
                                (in GitHub Actions: Mail als Issue, ntfy-Kanal aus Secret NTFY_KANAL,
                                Umgebungsvariable WTREK_VERTICE=aus laesst Vertice aus)
"""
import json
import logging
import logging.handlers
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
import datetime as dt
from pathlib import Path

BASIS = Path(__file__).resolve().parent
sys.path.insert(0, str(BASIS))
import logik  # noqa: E402
import quellen  # noqa: E402

CFG = json.loads((BASIS / "config.json").read_text(encoding="utf-8"))
ZUSTAND = BASIS / "zustand.json"
MAILSKRIPT = Path.home() / ".claude" / "mail" / "mail_senden.py"
CLOUD = bool(os.environ.get("GITHUB_ACTIONS"))
ENDE = dt.date(2027, 3, 3)  # letzter Tag; danach tut der Waechter nichts mehr
INTERVALL = 600  # Sekunden zwischen zwei Pruefungen im Dauerlauf

_lg = logging.getLogger("wtrek")
_lg.setLevel(logging.INFO)
_h = logging.handlers.RotatingFileHandler(BASIS / "waechter.log", maxBytes=400_000, backupCount=2,
                                          encoding="utf-8")
_h.setFormatter(logging.Formatter("%(asctime)s %(message)s", "%d.%m. %H:%M:%S"))
_lg.addHandler(_h)


def log(text):
    _lg.info(text)
    if sys.stdout:
        print(text)


# ------------------------------------------------------------------ Versand
def kanal():
    if os.environ.get("NTFY_KANAL"):
        return os.environ["NTFY_KANAL"]
    return json.loads((BASIS / CFG["ntfy_kanal_datei"]).read_text(encoding="utf-8"))["ntfy_kanal"]


def push(titel, text, prio="high", tags="mountain", click=None):
    kopf = {"Title": titel.encode("utf-8"), "Priority": prio, "Tags": tags}
    if click:
        kopf["Click"] = click
    req = urllib.request.Request(f"https://ntfy.sh/{kanal()}", data=text.encode("utf-8"),
                                 method="POST", headers=kopf)
    try:
        urllib.request.urlopen(req, timeout=20).read()
        return True
    except Exception as e:
        log(f"ntfy fehlgeschlagen: {type(e).__name__}")
        return False


def mail_issue(betreff, text):
    """Cloud: Mail ueber ein Issue im Repo (GitHub mailt an den zugewiesenen Besitzer)."""
    api = f"https://api.github.com/repos/{os.environ['GITHUB_REPOSITORY']}/issues"
    kopf = {"Authorization": f"Bearer {os.environ['GH_TOKEN']}",
            "Accept": "application/vnd.github+json", "Content-Type": "application/json",
            "User-Agent": "wtrek-waechter"}
    try:
        req = urllib.request.Request(api, method="POST", headers=kopf, data=json.dumps(
            {"title": betreff, "body": text,
             "assignees": [os.environ["GITHUB_REPOSITORY_OWNER"]]}).encode("utf-8"))
        nr = json.loads(urllib.request.urlopen(req, timeout=30).read())["number"]
        if betreff.startswith("TEST"):  # Testissue gleich wieder schliessen (Mail ist schon raus)
            req = urllib.request.Request(f"{api}/{nr}", method="PATCH", headers=kopf,
                                         data=json.dumps({"state": "closed"}).encode("utf-8"))
            urllib.request.urlopen(req, timeout=30).read()
        return True
    except Exception as e:
        log(f"Issue/Mail fehlgeschlagen: {type(e).__name__}: {e}")
        return False


def mail(betreff, text):
    if CLOUD and os.environ.get("GH_TOKEN"):
        return mail_issue(betreff, text)
    py = Path(sys.executable)
    if py.name.lower() == "pythonw.exe":
        py = py.with_name("python.exe")
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as f:
        f.write(text)
        pfad = f.name
    try:
        r = subprocess.run([str(py), str(MAILSKRIPT), "--an", CFG["mail_an"], "--betreff", betreff,
                            "--text", pfad, "--wichtig"], capture_output=True, text=True,
                           encoding="utf-8", timeout=120, stdin=subprocess.DEVNULL,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if r.returncode:
            log(f"Mail fehlgeschlagen (Code {r.returncode}): {(r.stderr or r.stdout).strip()[:200]}")
            return False
        return True
    finally:
        try:
            os.unlink(pfad)
        except OSError:
            pass


# ------------------------------------------------------------------ Texte
def datum(iso):
    j, m, t = iso.split("-")
    return f"{int(t)}.{int(m)}."


def meldetext(neu, alle):
    zeilen = []
    for k in alle:
        zeilen.append(("NEU: " if k in neu else "") + f"{k['richtung']}")
        for s in k["schritte"]:
            if s["art"] == "unbekannt":
                zeilen.append(f"  {datum(s['nacht'])} {s['name']}: Vertice-Nacht selbst pruefen (Abfrage klappte nicht)")
            else:
                zeilen.append(f"  {datum(s['nacht'])} {s['name']}: {s['art']}, frei: {s['detail']}")
        zeilen.append("")
    zeilen.append("Schnell buchen, die Plaetze sind knapp.")
    zeilen.append("Las Torres (Central, Chileno, Frances, Cuernos): " + CFG["links"]["lastorres"])
    zeilen.append("Vertice (Paine Grande, Grey): " + CFG["links"]["vertice"])
    return "\n".join(zeilen)


def kurztext(neu):
    teile = []
    for k in neu:
        pfad = " > ".join(f"{s['name']} ({'?' if s['art'] == 'unbekannt' else 'Miet' if s['art'] == logik.MIET else 'Zelt'})"
                          for s in k["schritte"])
        teile.append(f"{k['richtung']}: {pfad}")
    return "\n".join(teile)


# ------------------------------------------------------------------ Zustand
def lade_zustand():
    try:
        z = json.loads(ZUSTAND.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        z = {}
    z.setdefault("gemeldet", [])
    z.setdefault("fehler", {"lastorres": 0, "vertice": 0})
    z.setdefault("gewarnt", {"lastorres": False, "vertice": False})
    return z


def speichere_zustand(z):
    ZUSTAND.write_text(json.dumps(z, indent=2, ensure_ascii=False), encoding="utf-8")


# ------------------------------------------------------------------ Kern
def gebrauchte_naechte(cfg, quelle, nur_pid=None):
    """{platz: [naechte]}: nur die Naechte, in denen der Platz in einer Richtung gebraucht wird."""
    out = {}
    for pid, p in cfg["plaetze"].items():
        if p["quelle"] != quelle:
            continue
        ns = []
        for zonen in cfg["richtungen"].values():
            for n, z in zip(cfg["naechte"], zonen):
                if z == p["zone"] and n not in ns:
                    ns.append(n)
        out[pid] = sorted(ns)
    return out


def verarbeite(cfg, daten, zustand, sende_push, sende_mail):
    """Bildet Kombinationen, meldet neue (Push und Mail), aktualisiert den Zustand."""
    alle = logik.kombinationen(cfg, daten)
    neu, keys = logik.neue_meldung(alle, zustand["gemeldet"])
    if neu:
        text = meldetext(neu, alle)
        hat_vertice_frage = any(k["unbekannt"] for k in neu)
        betreff = "W-Trek: Kombination frei" + (" (Vertice selbst pruefen)" if hat_vertice_frage else "")
        click = cfg["links"]["lastorres"]
        sende_push(betreff, kurztext(neu) + "\nDetails per Mail.", click=click)
        sende_mail(betreff, text)
        log("GEMELDET: " + " || ".join(k["key"] for k in neu))
    zustand["gemeldet"] = keys
    return alle, neu


def durchlauf(voll=False, nur_anzeigen=False):
    z = lade_zustand()
    cfg = CFG
    daten = {}
    # Las Torres
    try:
        daten.update(quellen.lt_abfrage(cfg, gebrauchte_naechte(cfg, "lastorres"), log))
        lt_ok = all(v is not None for d in daten.values() for v in d.values())
    except Exception as e:
        log(f"Las Torres: Quelle gestoert: {e!r}")
        lt_ok = False
        for pid, ns in gebrauchte_naechte(cfg, "lastorres").items():
            daten[pid] = {n: None for n in ns}

    # Vertice
    vert_versucht = False
    vert_ok = True
    if os.environ.get("WTREK_VERTICE") == "aus":
        for pid, ns in gebrauchte_naechte(cfg, "vertice").items():
            daten[pid] = {n: None for n in ns}
        log("Vertice in dieser Umgebung aus: gilt als unbekannt")
    elif voll or not cfg["vertice_nur_wenn_noetig"] or logik.vertice_noetig(cfg, daten):
        vert_versucht = True
        try:
            daten.update(quellen.vertice_abfrage(cfg, gebrauchte_naechte(cfg, "vertice"), log,
                                                 debug_png=BASIS / "vertice-fehler.png"))
        except Exception as e:
            log(f"Vertice: Quelle gestoert: {str(e).splitlines()[0][:200]}")
            for pid, ns in gebrauchte_naechte(cfg, "vertice").items():
                daten[pid] = {n: None for n in ns}
        vert_ok = all(v is not None for pid in gebrauchte_naechte(cfg, "vertice")
                      for v in daten.get(pid, {}).values())
    else:
        log("Vertice uebersprungen: Las Torres laesst keine Kombination zu")

    if nur_anzeigen:
        for k in logik.kombinationen(cfg, daten):
            log("Kombination moeglich: " + k["key"])
        return daten

    # Fehlerzaehler je Quelle, einmalige Warnung
    for quelle, versucht, ok in (("lastorres", True, lt_ok), ("vertice", vert_versucht, vert_ok)):
        if not versucht:
            continue
        if ok:
            z["fehler"][quelle] = 0
            z["gewarnt"][quelle] = False
        else:
            z["fehler"][quelle] += 1
            log(f"{quelle}: Fehlschlag {z['fehler'][quelle]} in Folge")
            if z["fehler"][quelle] >= cfg["fehler_warnung_ab"] and not z["gewarnt"][quelle]:
                push("Waechter gestoert",
                     f"W-Trek-Waechter: Quelle {quelle} seit {cfg['fehler_warnung_ab']} Laeufen gestoert.",
                     prio="default", tags="warning")
                z["gewarnt"][quelle] = True

    alle, neu = verarbeite(cfg, daten, z, push, mail)
    log(f"Ergebnis: {len(alle)} Kombination(en), {len(neu)} neu gemeldet")
    speichere_zustand(z)
    return daten


def testversand():
    betreff = "TEST W-Trek-Waechter: Meldeweg"
    text = ("Das ist nur ein Test des Meldewegs. Es gibt keine freie Kombination.\n"
            "Wenn du das liest, kommen Push und Mail an.")
    a = push(betreff, text, prio="default", tags="white_check_mark")
    b = mail(betreff, text)
    log(f"Testversand: Push {'ok' if a else 'FEHLER'}, Mail {'ok' if b else 'FEHLER'}")


def schleife(minuten, voll):
    stop = time.monotonic() + minuten * 60
    while time.monotonic() < stop:
        if dt.datetime.utcnow().date() > ENDE:
            log("Nach dem 03.03.2027: Waechter beendet sich")
            return
        start = time.monotonic()
        try:
            durchlauf(voll=voll)
        except Exception as e:  # nie die Schleife abbrechen
            log(f"Unerwarteter Fehler: {e!r}")
        rest = INTERVALL - (time.monotonic() - start)
        if time.monotonic() + max(rest, 0) >= stop:
            return
        time.sleep(max(0, rest))


if __name__ == "__main__":
    try:
        if "--test" in sys.argv:
            testversand()
        elif "--schleife" in sys.argv:
            schleife(int(sys.argv[sys.argv.index("--schleife") + 1]), "--voll" in sys.argv)
        elif dt.date.today() > ENDE:
            log("Nach dem 03.03.2027: nichts mehr zu tun")
        else:
            durchlauf(voll="--voll" in sys.argv, nur_anzeigen="--status" in sys.argv)
    except Exception as e:  # nie abstuerzen ohne Log
        log(f"Unerwarteter Fehler: {e!r}")
