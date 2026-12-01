"""Reine Logik: aus den Verfuegbarkeiten gueltige Kombinationen bilden. Kein Netz, kein Dateizugriff.

daten[platz][nacht] ist
  None            : unbekannt (Abfrage fehlgeschlagen)
  []              : nichts frei fuer die Gruppe
  [{"art": "eigenes Zelt" | "Mietzelt", "menge": n, "detail": "..."}]
Fehlt ein Platz oder eine Nacht im Dict, gilt das als "nicht abgefragt" und zaehlt wie leer.
"""
EIGEN = "eigenes Zelt"
MIET = "Mietzelt"


def beste_option(optionen):
    """Eigenes Zelt vor Mietzelt, bei gleicher Art die groessere Menge."""
    if not optionen:
        return None
    return sorted(optionen, key=lambda o: (o["art"] != EIGEN, -o.get("menge", 0)))[0]


def wahl_je_nacht(cfg, daten, zone, nacht):
    """Bester Platz der Zone fuer die Nacht: bekannt vor unbekannt, eigenes Zelt vor Mietzelt,
    dann Reihenfolge aus der Konfiguration. None, wenn nichts moeglich ist."""
    kandidaten = []
    for reihe, (pid, p) in enumerate(cfg["plaetze"].items()):
        if p["zone"] != zone:
            continue
        if pid not in daten or nacht not in daten[pid]:
            continue
        opt = daten[pid][nacht]
        if opt is None:
            kandidaten.append((1, 0, reihe, pid, {"art": "unbekannt", "menge": 0, "detail": ""}))
        else:
            b = beste_option(opt)
            if b:
                kandidaten.append((0, b["art"] != EIGEN, reihe, pid, b))
    if not kandidaten:
        return None
    kandidaten.sort(key=lambda k: k[:3])
    _, _, _, pid, b = kandidaten[0]
    return {"nacht": nacht, "platz": pid, "name": cfg["plaetze"][pid]["name"],
            "art": b["art"], "menge": b["menge"], "detail": b.get("detail", "")}


def kombinationen(cfg, daten):
    """Je Richtung hoechstens eine Kombination (jeweils die beste je Nacht)."""
    out = []
    for richtung, zonen in cfg["richtungen"].items():
        schritte = []
        for nacht, zone in zip(cfg["naechte"], zonen):
            w = wahl_je_nacht(cfg, daten, zone, nacht)
            if not w:
                schritte = None
                break
            schritte.append(w)
        if schritte:
            key = richtung + "|" + "|".join(f"{s['platz']}:{s['art']}" for s in schritte)
            out.append({"key": key, "richtung": richtung, "schritte": schritte,
                        "unbekannt": any(s["art"] == "unbekannt" for s in schritte)})
    return out


def vertice_noetig(cfg, lt_daten):
    """Lohnt die teure Vertice-Abfrage? Nur, wenn mit Vertice als 'unbekannt' eine Kombination entstuende."""
    test = {pid: dict(n) for pid, n in lt_daten.items()}
    for pid, p in cfg["plaetze"].items():
        if p["quelle"] == "vertice":
            test[pid] = {n: None for n in cfg["naechte"]}
    return bool(kombinationen(cfg, test))


def neue_meldung(aktuell, gemeldet_keys):
    """(neue Kombinationen, Keys fuer die Zustandsdatei). Gemeldet wird, sobald ein Key neu ist.
    Verschwundene Keys fallen aus dem Zustand und werden bei Rueckkehr wieder gemeldet."""
    bekannt = set(gemeldet_keys)
    neu = [k for k in aktuell if k["key"] not in bekannt]
    return neu, [k["key"] for k in aktuell]
