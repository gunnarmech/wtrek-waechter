"""Test der Melde-Logik mit kuenstlichen Daten. Aufruf: python test_logik.py"""
import copy

import logik
import waechter

cfg = waechter.CFG
N1, N2, N3 = cfg["naechte"]
E = lambda m, art=logik.EIGEN: [{"art": art, "menge": m, "detail": f"{art} {m}"}]


def leer():
    d = {}
    for pid, p in cfg["plaetze"].items():
        d[pid] = {n: [] for n in cfg["naechte"]}
    return d


gesendet = []
push = lambda *a, **k: gesendet.append(("push", a[0]))
mail = lambda *a, **k: gesendet.append(("mail", a[0]))
z = {"gemeldet": [], "fehler": {}, "gewarnt": {}}

# 1) nichts frei: keine Meldung
alle, neu = waechter.verarbeite(cfg, leer(), z, push, mail)
assert not alle and not neu and not gesendet

# 2) West nach Ost komplett (Mietzelt in Central): genau eine Meldung (je ein Push und eine Mail)
d = leer()
d["paine_grande"][N1] = E(4)
d["cuernos"][N2] = E(2)
d["central"][N3] = E(5, logik.MIET)
alle, neu = waechter.verarbeite(cfg, d, z, push, mail)
assert len(alle) == 1 and len(neu) == 1, (alle, neu)
assert alle[0]["richtung"] == "West nach Ost" and alle[0]["schritte"][2]["art"] == logik.MIET
assert gesendet == [("push", "W-Trek: Kombination frei"), ("mail", "W-Trek: Kombination frei")], gesendet

# 3) zweiter Lauf, gleiche Daten: keine neue Meldung
gesendet.clear()
alle, neu = waechter.verarbeite(cfg, d, z, push, mail)
assert len(alle) == 1 and not neu and not gesendet

# 4) Kombination verschwindet, kommt wieder: erneut melden
alle, neu = waechter.verarbeite(cfg, leer(), z, push, mail)
assert not alle and z["gemeldet"] == []
alle, neu = waechter.verarbeite(cfg, d, z, push, mail)
assert len(neu) == 1 and len(gesendet) == 2

# 5) Menge aendert sich: keine neue Meldung
gesendet.clear()
d2 = copy.deepcopy(d)
d2["cuernos"][N2] = E(1)
alle, neu = waechter.verarbeite(cfg, d2, z, push, mail)
assert not neu and not gesendet

# 6) Vertice unbekannt (None) + Rest da: Meldung mit Hinweis
gesendet.clear()
z2 = {"gemeldet": [], "fehler": {}, "gewarnt": {}}
d3 = leer()
d3["paine_grande"][N1] = None
d3["grey"][N1] = None
d3["frances"][N2] = E(2)
d3["chileno"][N3] = E(3)
alle, neu = waechter.verarbeite(cfg, d3, z2, push, mail)
assert len(neu) == 1 and neu[0]["unbekannt"] and "selbst pruefen" in gesendet[0][1], gesendet
assert "selbst pruefen" in waechter.meldetext(neu, alle)

# 7) Eigenes Zelt hat Vorrang vor Mietzelt
d4 = leer()
d4["frances"][N2] = E(2, logik.MIET)
d4["cuernos"][N2] = E(2)
d4["paine_grande"][N1] = E(4)
d4["grey"][N1] = E(4)
d4["central"][N3] = E(2, logik.MIET)
d4["chileno"][N3] = E(2)
k = logik.kombinationen(cfg, d4)[0]
assert [s["platz"] for s in k["schritte"]] == ["paine_grande", "cuernos", "chileno"], k

# 8) Ost nach West
d5 = leer()
d5["central"][N1] = E(2)
d5["frances"][N2] = E(2)
d5["grey"][N3] = E(4)
ks = logik.kombinationen(cfg, d5)
assert len(ks) == 1 and ks[0]["richtung"] == "Ost nach West"

# 9) Vorfilter: ohne Mitte-Nacht lohnt Vertice nicht
assert not logik.vertice_noetig(cfg, {p: v for p, v in leer().items() if cfg["plaetze"][p]["quelle"] == "lastorres"})

print("alle Tests ok")
