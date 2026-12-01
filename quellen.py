"""Abfrage der beiden Quellen. Nur lesen, nichts buchen, keine persoenlichen Daten."""
import datetime as dt
import html
import re
import time

import requests

from logik import EIGEN, MIET

LT = "https://book.lastorres.com"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/128.0 Safari/537.36")
VERT = "https://booking.vertice.travel"


def _naechster_tag(iso):
    return (dt.date.fromisoformat(iso) + dt.timedelta(days=1)).isoformat()


def _kalendertag(iso):
    d = dt.date.fromisoformat(iso)
    return f"{d.strftime('%B')} {d.day}, {d.year}"


# ---------------------------------------------------------------- Las Torres
def lt_module(text):
    """Teilt die NightIframe-Antwort in Module: Liste von (name, detail, verfuegbar, max)."""
    out = []
    for p in text.split("Choose food")[0].split("<!-- Inicio Modulo -->")[1:]:
        sp = [re.sub(r"\s+", " ", html.unescape(re.sub("<[^>]+>", "", x))).strip()
              for x in re.findall(r"<span[^>]*>(.*?)</span>", p, re.S)]
        if len(sp) < 2:
            continue
        m = re.search(r"operacion\('[^']+',\s*1,\s*([^)]+)\)", p)
        try:
            maxm = int(m.group(1).strip()) if m else 0
        except ValueError:
            maxm = 0
        frei = "col-6 ml-auto text-right no-disp d-none" in p
        out.append((sp[0], sp[1], frei, maxm))
    return out


def lt_optionen(module):
    """Optionen fuer 4 Personen: nur '2 people'-Varianten, Einheit = 2 Personen, also MAX >= 2."""
    opts = []
    for name, detail, frei, maxm in module:
        n = name.lower()
        if "campsite on ground" in n:
            art = EIGEN
        elif "fully equipped" in n or "semi equipped" in n:
            art = MIET
        else:
            continue
        if not re.search(r"2 (people|person)", detail):
            continue
        if frei and maxm >= 2:
            opts.append({"art": art, "menge": maxm, "detail": f"{name} ({maxm} x 2 Pers.)"})
    return opts


def lt_sitzung():
    s = requests.Session()
    s.headers["User-Agent"] = UA
    r = s.get(f"{LT}/Booking/Night/?f_inicio=2027-03-02&f_fin=2027-03-05&idioma=en", timeout=30)
    r.raise_for_status()
    m = re.search(r'<form id="frmLoad" action="([^"]+)"', r.text)
    if m:  # Laenderauswahl Germany (USD-Tarif), keine persoenlichen Daten
        r = s.post(LT + html.unescape(m.group(1)),
                   data={"currency": "USD", "ga_client_id": "", "gclid": "", "gbraid": "", "wbraid": ""},
                   timeout=30)
        r.raise_for_status()
    k = re.search(r"var key\s*=\s*'([0-9a-f-]{36})'", r.text)
    if not k:
        raise RuntimeError("Las Torres: kein key gefunden")
    return s, k.group(1)


def lt_abfrage(cfg, wanted, log):
    """wanted: {platz_id: [nacht, ...]} -> {platz_id: {nacht: optionen|None}}.
    Schlaegt schon die Sitzung fehl, kommt eine Ausnahme (Quelle gestoert)."""
    s, key = lt_sitzung()
    out = {}
    for pid, nachte in wanted.items():
        sektor = cfg["plaetze"][pid]["sektor"]
        out[pid] = {}
        for n in nachte:
            try:
                r = s.get(LT + "/Booking/NightIframe", timeout=30,
                          params={"SECTOR": sektor, "key": key, "f_inicio": n, "f_fin": _naechster_tag(n)})
                r.raise_for_status()
                module = lt_module(r.text)
                if not module:
                    raise RuntimeError("keine Module erkannt")
                opts = lt_optionen(module)
                out[pid][n] = opts
                teile = [f"{m[0].split()[0]}{'' if 'Campsite' not in m[0] else '-Boden'} {'2P' if re.search('2 (people|person)', m[1]) else '1P'}={m[3] if m[2] else 0}" for m in module
                         if "equipped" in m[0].lower() or "campsite" in m[0].lower()]
                log(f"LT {cfg['plaetze'][pid]['name']} {n}: "
                    + (", ".join(f"{o['art']} {o['menge']}" for o in opts) or "nichts fuer 4")
                    + "  [" + "; ".join(teile) + "]")
            except Exception as e:
                out[pid][n] = None
                log(f"LT {cfg['plaetze'][pid]['name']} {n}: FEHLER {e!r}")
    return out


# ------------------------------------------------------------------- Vertice
def vertice_parse(body, hotel_id):
    """invcount der 'Individual camping site' (Plaetze je Person); 0 wenn nichts frei."""
    if not body:
        return 0
    ha = body[0].get("hotelAvailabilities")
    if not ha:
        return 0
    for h in ha:
        if str(h.get("hotel_id")) != str(hotel_id):
            continue
        n = 0
        for rt in h.get("room_types") or []:
            if "individual camping" in (rt.get("RoomName") or "").lower():
                n = max(n, int(rt.get("invcount") or 0))
        return n
    return 0


def vertice_abfrage(cfg, wanted, log, debug_png=None):
    """wanted: {platz_id: [nacht, ...]} -> {platz_id: {nacht: optionen|None}}.
    Je Platz ein kompletter Durchlauf der Buchungsseite (ein Direktaufruf der Unterseite bleibt an
    Cloudflare Turnstile haengen). Eigener Chrome, sichtbar, aber ausserhalb des Bildschirms:
    Headless wird von Turnstile blockiert."""
    from playwright.sync_api import sync_playwright
    out = {pid: {n: None for n in ns} for pid, ns in wanted.items()}
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome", headless=False,
                              ignore_default_args=["--enable-automation"],
                              args=["--disable-blink-features=AutomationControlled",
                                    "--window-position=-2400,-2400", "--mute-audio"])
        try:
            for pid, nachte in wanted.items():
                ctx = b.new_context(viewport={"width": 1280, "height": 1700}, locale="en-US")
                pg = ctx.new_page()
                pg.set_default_timeout(45000)
                try:
                    _vertice_platz(pg, pid, nachte, cfg, out, log)
                except Exception as e:
                    log(f"Vertice {cfg['plaetze'][pid]['name']}: FEHLER {str(e).splitlines()[0][:200]}")
                    if debug_png:
                        try:
                            pg.screenshot(path=str(debug_png))
                        except Exception:
                            pass
                finally:
                    ctx.close()
        finally:
            b.close()
    return out


def _vertice_platz(pg, pid, nachte, cfg, out, log):
    name = cfg["plaetze"][pid]["name"]
    hotel = cfg["plaetze"][pid]["hotel_id"]
    personen = cfg["personen"]
    pg.goto(VERT + "/booking", wait_until="domcontentloaded")
    pg.wait_for_selector(".sumaResta.pointer")
    time.sleep(3)
    for _ in range(personen):
        pg.locator(".sumaResta .fa-plus").first.click()
        time.sleep(0.4)
    pg.get_by_text("No", exact=True).first.click()
    pg.get_by_role("button", name="Continue").click()
    time.sleep(4)
    pg.mouse.click(200, 600)  # Karte "W Circuit"
    pg.wait_for_url("**/grey-paine-grande**")
    pg.wait_for_selector(".image-card")
    pg.wait_for_function(
        "()=>!document.querySelector('.cdk-overlay-container').innerText.includes('Wait a moment')",
        timeout=60000)
    time.sleep(2)
    # erste Karte = Grey, zweite = Paine Grande; Gegenprobe ueber die hotel_id der Anfrage
    pg.locator(".image-card").nth(0 if pid == "grey" else 1).click()
    pg.get_by_text("Yes, I want to choose my dates").click()
    time.sleep(1)
    pg.get_by_text("Select Dates").first.click()
    time.sleep(2)
    for n in nachte:
        von, bis = _kalendertag(n), _kalendertag(_naechster_tag(n))
        pg.locator('[aria-label="Open calendar"]').first.click()
        time.sleep(1)
        for _ in range(16):
            if pg.locator(f'[aria-label="{von}"]').count():
                break
            pg.locator('[aria-label="Next month"]').click()
            time.sleep(0.3)
        pg.locator(f'[aria-label="{von}"]').click()
        with pg.expect_response(lambda r: "fns/availability" in r.url, timeout=45000) as ri:
            pg.locator(f'[aria-label="{bis}"]').click()
        r = ri.value
        req = r.request.post_data_json
        req = req[0] if isinstance(req, list) else req
        if str(req.get("hotel_id")) != str(hotel) or req.get("start_date") != n:
            raise RuntimeError(f"Anfrage passt nicht: {req}")
        inv = vertice_parse(r.json(), hotel)
        out[pid][n] = ([{"art": EIGEN, "menge": inv, "detail": f"Individual camping site ({inv} Plaetze)"}]
                       if inv >= personen else [])
        log(f"Vertice {name} {n}: invcount {inv}" + ("" if inv >= personen else f" (unter {personen})"))
        time.sleep(1)
        retry = pg.get_by_role("button", name="Retry")
        if retry.count() and retry.first.is_visible():
            retry.first.click()
            time.sleep(1)
