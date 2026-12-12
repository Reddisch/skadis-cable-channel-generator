"""
Kanalverlauf planen (eigenes Fenster, geöffnet aus der Anordnung).

Anders als in „Kanal zeichnen“ (kanal_zeichnen.py) wird hier zuerst der ganze Verlauf als Mittellinien
gezeichnet – Strecke für Strecke, nur waagerecht oder senkrecht, Klick auf den Anfang und Klick auf das Ende.
Die Linien liegen auf dem 10-mm-Raster; ihre Breite bekommen sie erst aus der eingestellten Kanalbreite.
Daraus entscheidet das Programm selbst, was entsteht:
  Ecke -> Kanal-Winkel, Abzweig -> T-Stück, Kreuzung -> Kanal-Kreuzung, Strecke -> gerade Kanäle.
Die Arme (Abgänge) der Winkel/T-Stücke/Kreuzungen werden so lang, wie es das Druckbett erlaubt, jeder Arm mit
eigener Länge. Zwischen zwei Abzweigen liegt der Stoß möglichst mittig; reichen zwei Arme nicht, kommen gleich
lange gerade Stücke dazwischen.

Koordinaten: Linienpunkt (X, Y) = Mittellinie bei X·10 mm von links, Y·10 mm von unten. Bei einer Breite von
b Spalten (B = 2·b halbe Felder) belegt der Kanal quer zur Linie die halben Felder X-b .. X+b-1 bzw. Y-b .. Y+b-1.
Rechtecke von Teilen wie in kanal_zeichnen: halbe Felder (c0, r0, c1, r1), jeweils einschließlich.
"""

import json
import math

from PySide6 import QtCore, QtGui, QtWidgets

import skadis
import skadis_gui as gui
from i18n import T
import kanal_zeichnen as kz
from kanal_zeichnen import E, RICHT, GEGEN, stuecke, max_felder

RASTER = skadis.RASTER
SENK = ("unten", "oben")
WAAG = ("links", "rechts")


def _richtung(dx, dy):
    return next(s for s, d in RICHT.items() if d == (dx, dy))


def _strecken(linien):
    """(Anfang, Ende, Breite oder None) je Linie; Linien sind ((x0, y0), (x1, y1)) oder mit Breite als 3. Wert."""
    for l in linien:
        yield l[0], l[1], (l[2] if len(l) > 2 else None)


def nachbarschaft(linien):
    """Linien [((x0, y0), (x1, y1)[, Breite]), …] -> {Punkt: Menge der Richtungen, in die eine Linie weitergeht}.
    Schräge Linien werden ignoriert; Punkte, die mehrere Linien gemeinsam haben, verbinden sie."""
    nb = {}
    for (x0, y0), (x1, y1), _ in _strecken(linien):
        if (x0 != x1) == (y0 != y1):
            continue                                  # schräg oder nur ein Punkt
        dx, dy = (x1 > x0) - (x1 < x0), (y1 > y0) - (y1 < y0)
        for k in range(max(abs(x1 - x0), abs(y1 - y0))):
            a = (x0 + k * dx, y0 + k * dy)
            b = (a[0] + dx, a[1] + dy)
            nb.setdefault(a, set()).add(_richtung(dx, dy))
            nb.setdefault(b, set()).add(_richtung(-dx, -dy))
    return nb


def kanten_breiten(linien, standard):
    """{(Punkt, Richtung): Menge der Breiten} je Rasterschritt – Linien ohne eigene Breite haben standard.
    Mehr als eine Breite heißt: zwei verschieden breite Linien liegen aufeinander."""
    bw = {}
    for (x0, y0), (x1, y1), w in _strecken(linien):
        if (x0 != x1) == (y0 != y1):
            continue
        w = int(standard if w is None else w)
        dx, dy = (x1 > x0) - (x1 < x0), (y1 > y0) - (y1 < y0)
        for k in range(max(abs(x1 - x0), abs(y1 - y0))):
            a = (x0 + k * dx, y0 + k * dy)
            b = (a[0] + dx, a[1] + dy)
            bw.setdefault((a, _richtung(dx, dy)), set()).add(w)
            bw.setdefault((b, _richtung(-dx, -dy)), set()).add(w)
    return bw


def knoten_von(nb):
    """Punkte, an denen ein Abzweig entsteht: Ecke, T oder Kreuzung."""
    return {c for c, s in nb.items() if len(s) >= 3 or (len(s) == 2 and GEGEN[next(iter(s))] not in s)}


def _zeilen(hoehe):
    """Höhe in mm -> ganze Zeilen (Breite eines waagerechten Kanals) oder None."""
    n = round(hoehe / RASTER)
    return n if n >= 1 and abs(hoehe - n * RASTER) < 0.01 else None


def mittellinien(p, x, y):
    """Mittellinien eines vorhandenen Teils der Anordnung (Lage x/y in mm = linke untere Ecke des Grundrisses)
    als Linien im Planraster mit ihrer Breite: [(Anfang, Ende, Breite)] – nur Kanäle und Abzweige mit
    Breiten in ganzen Spalten/Zeilen, sonst None."""
    art = p.get("art")
    try:
        if art == "kanal":
            senkrecht = p.get("richtung") == "vertikal"
            w = p["spalten"] if senkrecht else _zeilen(p["hoehe"])
            if not w:
                return None
            B, H = skadis.abmessungen("kanal", p["spalten"], p["hoehe"], p["richtung"])
            if senkrecht:
                X = round((x + B / 2) / E)
                return [((X, round(y / E)), (X, round((y + H) / E)), w)]
            Y = round((y + H / 2) / E)
            return [((round(x / E), Y), (round((x + B) / E), Y), w)]
        if art in skadis.ABZWEIGE:
            bh = _zeilen(p["hoehe"])
            if not bh:
                return None
            H = p["hoehe"]
            lay = skadis.abzweig_layout(art, p.get("richtung"), p["spalten"], H, p["abgang_v"], p["abgang_h"])
            x0, y0 = lay["bbox"][:2]
            (lu, lo), (ll, lr) = skadis.abgang_paar(p["abgang_v"]), skadis.abgang_paar(p["abgang_h"])
            cx, cy = x - x0 + lay["br"] / 2, y - y0 + H / 2
            enden = {"links": (x - x0 - ll, cy), "rechts": (x - x0 + lay["br"] + lr, cy),
                     "unten": (cx, y - y0 - lu), "oben": (cx, y - y0 + H + lo)}
            C = (round(cx / E), round(cy / E))
            return [(C, (round(ex / E), round(ey / E)), bh if s in WAAG else int(p["spalten"]))
                    for s, (ex, ey) in enden.items() if s in lay["offen"]]
    except (skadis.ParameterFehler, KeyError, TypeError, ValueError):
        return None
    return None


def betroffene(linien, bestand):
    """Welche vorhandenen Teile (bestand = [(Teil, Mittellinien)]) bekommen durch die neuen Linien einen
    Abzweig – eine neue Linie kreuzt sie, zweigt von ihnen ab oder knickt an ihrem Ende ab? Diese Teile werden
    beim Übernehmen neu aufgeteilt und ersetzt. Eine Linie, die ein Kanalende nur gerade verlängert, lässt das
    vorhandene Teil stehen."""
    neu = set(nachbarschaft(linien))
    if not neu:
        return []
    knoten = knoten_von(nachbarschaft(list(linien) + [l for _, segs in bestand for l in segs]))
    return [(t, segs) for t, segs in bestand if set(nachbarschaft(segs)) & neu & knoten]


def falsch_im_raster(linien, breite, schritt):
    """Linienpunkte, deren Kanal nicht auf ganzen Spalten/Zeilen läge (nur im Ganz-Raster von Bedeutung)."""
    if schritt != 2:
        return set()
    out = set()
    for (c, s), ws in kanten_breiten(linien, breite).items():
        for w in ws:
            if (c[0] - w) % 2 if s in SENK else (c[1] - w) % 2:     # quer zur Linie zählt
                out.add(c)
    return out


# --------------------------------------------------------------------------------------
# Zerlegung des Plans in Teile (ohne Qt, testbar)
# --------------------------------------------------------------------------------------
def zerlegen_plan(nb, breite, laenge_max=10, schritt=1, platte=None, abzweig_max=None, bw=None):
    """nb: Ergebnis von nachbarschaft(); breite: Kanalbreite in Spalten (für Linien ohne eigene Breite);
    bw: kanten_breiten() – Breite je Linie, Abzweige verbinden dann verschieden breite Kanäle (senkrechte Arme
    = Spalten, waagerechte Arme = Höhe); laenge_max: längstes gerades Stück in ganzen Feldern – Zahl oder
    Funktion Breite -> Felder; abzweig_max: größte Ausdehnung eines Abzweigs je Richtung in Feldern (auch halbe);
    schritt: 1 = Armlängen auch in halben Feldern, 2 = nur ganze; platte: (Spalten, Zeilen) oder None.
    Ergebnis wie kanal_zeichnen.zerlegen: (teile, konflikte); Abzweige haben zusätzlich arme={Seite: halbe Felder}
    und abgang_v / abgang_h als Zahl oder Paar (unten, oben) / (links, rechts) in mm."""
    b = int(breite)
    bw = bw or {}

    def L_von(w):
        n = laenge_max(w) if callable(laenge_max) else laenge_max
        return 2 * max(1, int(n))

    if abzweig_max is None:
        abzweig_max = (laenge_max(b) if callable(laenge_max) else laenge_max)
    J = int(round(2 * abzweig_max))

    def breite_von(c, s):
        w = bw.get((c, s))
        return max(w) if w else b

    knoten = {c: s for c, s in nb.items()
              if len(s) >= 3 or (len(s) == 2 and GEGEN[next(iter(s))] not in s)}

    # Breiten je Abzweig: senkrechte Arme bv Spalten, waagerechte bh Zeilen – je Achse nur eine Breite
    kb = {}
    ungleich = set()                                   # Abzweige mit zwei Breiten auf einer Achse
    for k, offen in knoten.items():
        v = {breite_von(k, s) for s in offen if s in SENK}
        h = {breite_von(k, s) for s in offen if s in WAAG}
        if len(v) > 1 or len(h) > 1 or any(len(bw.get((k, s), ())) > 1 for s in offen):
            ungleich.add(k)
        kb[k] = (max(v), max(h))

    def cap_achse(k, s):
        """Längster Arm an dieser Seite, wenn er auf seiner Achse allein ist."""
        c = J - 2 * kb[k][0 if s in WAAG else 1]
        return max(0, c - c % schritt)

    # ---- Läufe: Linienstücke zwischen Knoten bzw. offenen Enden ----
    gesehen = set()                                    # (Punkt, Richtung) bereits abgelaufen

    def gehe(c, s):
        dx, dy = RICHT[s]
        z = c
        while True:
            gesehen.add((z, s))
            z = (z[0] + dx, z[1] + dy)
            gesehen.add((z, GEGEN[s]))
            if z in knoten or s not in nb.get(z, ()):
                return z

    laeufe = []

    def lauf_neu(p, q, s):
        waagerecht = s in WAAG
        a, e = (p, q) if (p[0] + p[1]) <= (q[0] + q[1]) else (q, p)       # a = links bzw. unten
        k_a = a if a in knoten else None
        k_e = e if e in knoten else None
        vor = "rechts" if waagerecht else "oben"
        dx, dy = RICHT[vor]
        breiten, z = set(), a                          # Breite(n) entlang des Laufs
        while z != e:
            breiten |= bw.get((z, vor), {b})
            z = (z[0] + dx, z[1] + dy)
        w = max(breiten) if breiten else b
        achse = 0 if waagerecht else 1                 # Abzweig-Kern: waagerecht bv Spalten, senkrecht bh Zeilen
        if waagerecht:
            von = a[0] + kb[k_a][0] if k_a else a[0]
            bis = e[0] - kb[k_e][0] - 1 if k_e else e[0] - 1
            fest = a[1]
        else:
            von = a[1] + kb[k_a][1] if k_a else a[1]
            bis = e[1] - kb[k_e][1] - 1 if k_e else e[1] - 1
            fest = a[0]
        laeufe.append(dict(waagerecht=waagerecht, a=a, e=e, k_a=k_a, k_e=k_e, von=von, bis=bis, fest=fest,
                           w=w, gemischt=len(breiten) > 1, x_fest=fest - w, s_a=vor,
                           s_e="links" if waagerecht else "unten", achse=achse))

    for k in sorted(knoten):
        for s in sorted(knoten[k]):
            if (k, s) not in gesehen:
                lauf_neu(k, gehe(k, s), s)
    for c in sorted(nb):
        if len(nb[c]) == 1 and (c, next(iter(nb[c]))) not in gesehen:
            s = next(iter(nb[c]))
            lauf_neu(c, gehe(c, s), s)

    anschluss = {}
    for lauf in laeufe:
        if lauf["k_a"]:
            anschluss[(lauf["k_a"], lauf["s_a"])] = lauf
        if lauf["k_e"]:
            anschluss[(lauf["k_e"], lauf["s_e"])] = lauf

    def aufrunden(lauf, von, bis):
        """Halbe Länge an einem offenen Ende auf ganze Felder verlängern (erst am Ende, dann am Anfang)."""
        if (bis - von + 1) % 2 == 0 or bis < von:
            return von, bis
        grenze = None if platte is None else 2 * platte[0 if lauf["waagerecht"] else 1] - 1
        if lauf["k_e"] is None and (grenze is None or bis + 1 <= grenze):
            return von, bis + 1
        if lauf["k_a"] is None and von - 1 >= 0:
            return von - 1, bis
        return von, bis

    def verteilen(lauf, cap):
        """Beste Armlängen (na, ne) an den Enden des Laufs und die geraden Stücke dazwischen.
        Reihenfolge: wenige Teile, keine Arme der Länge 0, nicht über das Linienende hinaus, lange Arme,
        Stoß möglichst mittig."""
        R = lauf["bis"] - lauf["von"] + 1
        ca = cap[(lauf["k_a"], lauf["s_a"])] if lauf["k_a"] else 0
        ce = cap[(lauf["k_e"], lauf["s_e"])] if lauf["k_e"] else 0
        beste = None
        for na in range(0, max(0, min(ca, R)) + 1, schritt):
            for ne in range(0, max(0, min(ce, R - na)) + 1, schritt):
                von, bis = lauf["von"] + na, lauf["bis"] - ne
                if bis < von:
                    if bis != von - 1:
                        continue
                    laengen = []
                    laenger = 0
                else:
                    v0, b0 = von, bis
                    von, bis = aufrunden(lauf, von, bis)
                    laenger = (v0, b0) != (von, bis)
                    laengen = stuecke(lauf["waagerecht"], von, bis - von + 1, lauf["x_fest"], lauf["w"],
                                      L_von(lauf["w"]))
                    if laengen is None:
                        continue
                null = (lauf["k_a"] is not None and na == 0) + (lauf["k_e"] is not None and ne == 0)
                mitte = abs(na - ne) if lauf["k_a"] and lauf["k_e"] else 0
                wert = (len(laengen), null if R > 0 else 0, laenger, -(na + ne), mitte)
                if beste is None or wert < beste[0]:
                    beste = (wert, na, ne, von, laengen, False)
        if beste is None:                              # keine gültige Teilung: Rest als ein Stück, rot
            Rp = max(0, R)
            na = min(ca, Rp // 2 if lauf["k_e"] else Rp) if lauf["k_a"] else 0
            na -= na % schritt
            ne = min(ce, Rp - na) if lauf["k_e"] else 0
            ne -= ne % schritt
            von, bis = lauf["von"] + na, lauf["bis"] - ne
            beste = (None, na, ne, von, [bis - von + 1] if bis >= von else [], bis >= von)
        return beste[1:]

    # ---- Armlängen: je Lauf verteilen, dann die Achsen der Abzweige aufs Druckbett begrenzen ----
    cap = {(k, s): cap_achse(k, s) for k in knoten for s in knoten[k]}
    for _ in range(100):
        ergebnis = [verteilen(lauf, cap) for lauf in laeufe]
        arm = {}
        for lauf, (na, ne, *_r) in zip(laeufe, ergebnis):
            if lauf["k_a"]:
                arm[(lauf["k_a"], lauf["s_a"])] = na
            if lauf["k_e"]:
                arm[(lauf["k_e"], lauf["s_e"])] = ne
        geaendert = False
        for k, offen in knoten.items():
            for s1, s2 in (SENK, WAAG):
                if s1 not in offen or s2 not in offen:
                    continue
                x, y = arm.get((k, s1), 0), arm.get((k, s2), 0)
                cap0 = cap_achse(k, s1)
                if x + y <= cap0:
                    continue
                if min(x, y) <= cap0 // 2:             # kurzer Arm bleibt, langer bekommt den Rest
                    gross = s1 if x > y else s2
                    neu = cap0 - min(x, y)
                    neu -= neu % schritt
                    cap[(k, gross)] = min(cap[(k, gross)], neu)
                else:                                  # beide lang: je die Hälfte
                    halb = cap0 // 2 - (cap0 // 2) % schritt
                    cap[(k, s1)] = min(cap[(k, s1)], halb)
                    cap[(k, s2)] = min(cap[(k, s2)], halb)
                geaendert = True
        if not geaendert:
            break

    # ---- Teile ----
    teile = []
    knoten_nr = {}
    arme = {}
    for k, offen in sorted(knoten.items()):
        n = {s: arm.get((k, s), 0) if s in offen else 0 for s in RICHT}
        arme[k] = n
        X, Y = k
        bv, bh = kb[k]
        kern = (X - bv, Y - bh, X + bv - 1, Y + bh - 1)
        waagerecht = (kern[0] - n["links"], kern[1], kern[2] + n["rechts"], kern[3])
        senkrecht = (kern[0], kern[1] - n["unten"], kern[2], kern[3] + n["oben"])
        rect = (waagerecht[0], senkrecht[1], waagerecht[2], senkrecht[3])
        if len(offen) == 4:
            art, richtung = "kreuz", None
        elif len(offen) == 3:
            fehlt = next(s for s in RICHT if s not in offen)
            art, richtung = "t_stueck", GEGEN[fehlt]
        else:
            art = "winkel"
            richtung = f"{next(s for s in offen if s in SENK)}_{next(s for s in offen if s in WAAG)}"
        knoten_nr[k] = len(teile)
        teile.append(dict(art=art, richtung=richtung, spalten=bv, hoehe=float(bh * RASTER),
                          abgang_v=skadis.abgang_wert(n["unten"] * E, n["oben"] * E),
                          abgang_h=skadis.abgang_wert(n["links"] * E, n["rechts"] * E),
                          arme=n, rect=rect, form=[waagerecht, senkrecht], kern=kern))

    ungueltig = {knoten_nr[k] for k in ungleich}
    for lauf, (na, ne, von, laengen, falsch) in zip(laeufe, ergebnis):
        if falsch or lauf["gemischt"]:
            ungueltig.update(range(len(teile), len(teile) + max(1, len(laengen))))
        lauf["teile"] = list(range(len(teile), len(teile) + len(laengen)))
        start = von
        w = lauf["w"]
        for stueck in laengen:
            if lauf["waagerecht"]:
                y = lauf["fest"]
                rect = (start, y - w, start + stueck - 1, y + w - 1)
                teile.append(dict(art="kanal", richtung="horizontal", spalten=max(1, stueck // 2),
                                  hoehe=float(w * RASTER), abgang_v=0.0, abgang_h=0.0, rect=rect, form=[rect],
                                  kern=rect))
            else:
                x = lauf["fest"]
                rect = (x - w, start, x + w - 1, start + stueck - 1)
                teile.append(dict(art="kanal", richtung="vertikal", spalten=w, hoehe=float(stueck * E),
                                  abgang_v=0.0, abgang_h=0.0, rect=rect, form=[rect], kern=rect))
            start += stueck

    # ---- Konflikte (wie kanal_zeichnen.zerlegen) ----
    verbunden = set()

    def nachbar(k, seite):
        """Teil, das an dieser Seite des Abzweigs anschließt."""
        lauf = anschluss.get((k, seite))
        if lauf is None:
            return None
        nr = lauf["teile"]
        if nr:
            return nr[0] if lauf["k_a"] == k and lauf["s_a"] == seite else nr[-1]
        anderer = lauf["k_e"] if (lauf["k_a"] == k and lauf["s_a"] == seite) else lauf["k_a"]
        return knoten_nr.get(anderer)

    for lauf in laeufe:
        nr = lauf["teile"]
        verbunden.update(zip(nr, nr[1:]))
        if lauf["k_a"]:
            verbunden.add((knoten_nr[lauf["k_a"]], nr[0] if nr else knoten_nr.get(lauf["k_e"], -1)))
        if lauf["k_e"]:
            verbunden.add((knoten_nr[lauf["k_e"]], nr[-1] if nr else knoten_nr.get(lauf["k_a"], -1)))
    verbunden |= {(y, x) for x, y in verbunden}

    konflikte = set(ungueltig)
    for x in range(len(teile)):
        for y in range(x + 1, len(teile)):
            d = 0 if (x, y) in verbunden else 1
            if any(a[0] <= c[2] + d and c[0] <= a[2] + d and a[1] <= c[3] + d and c[1] <= a[3] + d
                   for a in teile[x]["form"] for c in teile[y]["form"]):
                konflikte.update((x, y))

    # Innenecken: ein Arm der Länge 0 lässt das Nachbarteil direkt an den Kern stoßen -> Überlappung an der Ecke
    for k, offen in knoten.items():
        n = arme[k]
        for sv in (s for s in offen if s in SENK):
            for sh in (s for s in offen if s in WAAG):
                if n[sv] and n[sh]:
                    continue
                paar = {knoten_nr[k] if n[sv] else nachbar(k, sv), knoten_nr[k] if n[sh] else nachbar(k, sh)}
                paar.discard(None)
                if len(paar) == 2:
                    konflikte.update(paar)
    return teile, konflikte


def plan_punkt(x, y, sp, ze, b, s):
    """Mausposition (mm) -> nächster Linienpunkt. Im Ganz-Raster (s = 2) nur Punkte, deren Kanal auf ganzen
    Spalten/Zeilen liegt; der Kanal bleibt auf der Platte."""
    X = s * round((x / E - b) / s) + b
    Y = s * round((y / E - b) / s) + b
    X = min(max(X, b), 2 * sp - b)
    Y = min(max(Y, b), 2 * ze - b)
    return int(X), int(Y)


def gerade_bis(a, c):
    """Endpunkt einer waagerechten bzw. senkrechten Strecke von a in Richtung c (die größere Abweichung zählt)."""
    if abs(c[0] - a[0]) >= abs(c[1] - a[1]):
        return (c[0], a[1])
    return (a[0], c[1])


RICHTUNGEN_45 = [(1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1)]


def schraeg_bis(a, c):
    """Endpunkt einer Strecke von a in Richtung c – waagerecht, senkrecht oder 45° (die nächstliegende)."""
    dx, dy = c[0] - a[0], c[1] - a[1]
    if dx == dy == 0:
        return a
    best = max(RICHTUNGEN_45, key=lambda d: (dx * d[0] + dy * d[1]) / math.hypot(*d))
    n = round((dx * best[0] + dy * best[1]) / (best[0] ** 2 + best[1] ** 2))
    return (a[0] + n * best[0], a[1] + n * best[1])


def richtung_ok(a, b):
    """Strecke a -> b waagerecht, senkrecht oder 45°?"""
    dx, dy = b[0] - a[0], b[1] - a[1]
    return (dx or dy) and (dx == 0 or dy == 0 or abs(dx) == abs(dy))


def _schneiden(p1, p2, p3, p4):
    """Schneiden oder berühren sich die Strecken p1p2 und p3p4?"""
    def kreuz(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    def auf(a, b, c):
        return min(a[0], b[0]) <= c[0] <= max(a[0], b[0]) and min(a[1], b[1]) <= c[1] <= max(a[1], b[1])
    d1, d2, d3, d4 = kreuz(p3, p4, p1), kreuz(p3, p4, p2), kreuz(p1, p2, p3), kreuz(p1, p2, p4)
    if ((d1 > 0) != (d2 > 0)) and ((d3 > 0) != (d4 > 0)) and d1 and d2 and d3 and d4:
        return True
    return (d1 == 0 and auf(p3, p4, p1)) or (d2 == 0 and auf(p3, p4, p2)) or \
        (d3 == 0 and auf(p1, p2, p3)) or (d4 == 0 and auf(p1, p2, p4))


def umriss_einfach(poly):
    """Geschlossener Umriss ohne Selbstüberschneidung, alle Kanten waagerecht/senkrecht/45°?"""
    n = len(poly)
    if n < 3 or len(set(poly)) != n:
        return False
    kanten = [(poly[i], poly[(i + 1) % n]) for i in range(n)]
    if not all(richtung_ok(a, b) for a, b in kanten):
        return False
    for i in range(n):
        for j in range(i + 1, n):
            if j == i + 1 or (i == 0 and j == n - 1):
                continue                               # Nachbarkanten teilen nur ihren Eckpunkt
            if _schneiden(*kanten[i], *kanten[j]):
                return False
    return True


def gehaeuse_teil(poly):
    """Gezeichneter Umriss (Punkte in halben Feldern) -> Teil wie aus zerlegen_plan (art "gehaeuse", umriss in mm
    ab der linken unteren Ecke) – rect = umschließendes Rechteck in halben Feldern."""
    xs, ys = [p[0] for p in poly], [p[1] for p in poly]
    x0, y0 = min(xs), min(ys)
    breite, hoehe = (max(xs) - x0) * E, (max(ys) - y0) * E
    rect = (x0, y0, max(xs) - 1, max(ys) - 1)
    return dict(art="gehaeuse", richtung=None, spalten=max(1, int(round(breite / RASTER))), hoehe=float(hoehe),
                abgang_v=0.0, abgang_h=0.0, umriss=[[(x - x0) * E, (y - y0) * E] for x, y in poly],
                poly=list(poly), rect=rect, form=[], kern=rect)


def _abstand_strecke(p, a, b):
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    t = 0.0 if dx == dy == 0 else max(0.0, min(1.0, ((p[0] - ax) * dx + (p[1] - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(p[0] - ax - t * dx, p[1] - ay - t * dy)


# --------------------------------------------------------------------------------------
# Zeichenfläche
# --------------------------------------------------------------------------------------
class PlanFlaeche(kz.Flaeche):
    def __init__(self, fenster):
        super().__init__(fenster)
        self.start = None                  # Anfang der nächsten Strecke (laufender Linienzug) oder None
        self.poly = []                     # Gehäuse-Umriss, der gerade gezeichnet wird

    def punkt(self, pos):
        sp, ze = self.platte()
        r = self.form()[1]
        x = (pos.x() - self.RAND) / self.zoom - r
        y = ze * RASTER + r - (pos.y() - self.RAND) / self.zoom
        if self.f.gehaeuse_modus():          # Umriss: Rasterlinien (Ganz-Raster: ganze Spalten/Zeilen)
            s = self.f.schritt()
            return (int(min(max(s * round(x / E / s), 0), 2 * sp)), int(min(max(s * round(y / E / s), 0), 2 * ze)))
        return plan_punkt(x, y, sp, ze, self.f.breite.value(), self.f.schritt())

    def modus_gewechselt(self):
        self.start = None
        self.poly = []
        self.maus = None
        self.update()

    def mm_von(self, pos):
        sp, ze = self.platte()
        r = self.form()[1]
        return ((pos.x() - self.RAND) / self.zoom - r, ze * RASTER + r - (pos.y() - self.RAND) / self.zoom)

    def ziel(self):
        """Ende der Strecke, die ein Klick jetzt setzen würde."""
        if self.maus is None:
            return None
        if self.f.gehaeuse_modus():
            return schraeg_bis(self.poly[-1], self.maus) if self.poly else self.maus
        return gerade_bis(self.start, self.maus) if self.start is not None else self.maus

    # ---- Gehäuse-Umriss ----
    def _umriss_schliessen(self):
        """Umriss fertig: als Gehäuse übernehmen, wenn er gültig ist."""
        if len(self.poly) >= 3 and richtung_ok(self.poly[-1], self.poly[0]) and umriss_einfach(self.poly):
            self.f.merken()
            self.f.gehaeuse.append(list(self.poly))
            self.poly = []
            self.geaendert.emit()
        else:
            self.f.statusBar().showMessage(T("Umriss lässt sich so nicht schließen: die letzte Kante muss waagerecht, "
                                             "senkrecht oder 45° zum Startpunkt laufen, und Kanten dürfen sich nicht "
                                             "kreuzen."), 8000)

    def _gehaeuse_maus(self, e):
        self.maus = self.punkt(e.position())          # Klick zählt dort, wo er ist (auch ohne Mausbewegung)
        if e.button() == QtCore.Qt.LeftButton:
            c = self.ziel()
            if c is None:
                return
            if not self.poly:
                self.poly = [c]
            elif c == self.poly[0] and len(self.poly) >= 3:
                self._umriss_schliessen()
            elif c != self.poly[-1]:
                self.poly.append(c)
        elif e.button() == QtCore.Qt.RightButton:
            if self.poly:                           # letzten Punkt zurücknehmen
                self.poly.pop()
            else:                                   # Gehäuse unter der Maus löschen
                x, y = self.mm_von(e.position())
                for n in range(len(self.f.gehaeuse) - 1, -1, -1):
                    if skadis._im_poly([(px * E, py * E) for px, py in self.f.gehaeuse[n]], x, y):
                        self.f.merken()
                        del self.f.gehaeuse[n]
                        self.geaendert.emit()
                        break
        self.update()

    # ---- Maus / Tastatur ----
    def mousePressEvent(self, e):
        if self.f.gehaeuse_modus():
            self._gehaeuse_maus(e)
            return
        c = self.punkt(e.position())
        if e.button() == QtCore.Qt.LeftButton:
            if self.start is None:
                self.start = c
            else:
                ende = gerade_bis(self.start, c)
                if ende != self.start:
                    self.f.merken()
                    self.f.linien.append((self.start, ende))
                    self.start = ende
                    self.geaendert.emit()
        elif e.button() == QtCore.Qt.RightButton:
            if self.start is not None:             # Linienzug beenden
                self.start = None
            else:                                  # Strecke unter der Maus löschen
                self._loeschen(e.position())
        self.update()

    def mouseDoubleClickEvent(self, e):
        if e.button() != QtCore.Qt.LeftButton:
            return
        if self.f.gehaeuse_modus():                # Doppelklick schließt den Umriss
            if self.poly:
                self._umriss_schliessen()
        else:
            self.start = None                      # Doppelklick beendet den Linienzug
        self.update()

    def mouseMoveEvent(self, e):
        c = self.punkt(e.position())
        if c != self.maus:
            self.maus = c
            self.update()

    def mouseReleaseEvent(self, e):
        pass

    def keyPressEvent(self, e):
        if e.key() == QtCore.Qt.Key_Escape:
            self.start = None
            self.poly = []
            self.update()
        else:
            super().keyPressEvent(e)

    def _loeschen(self, pos):
        x, y = self.mm_von(pos)
        q = (x / E, y / E)
        if not self.f.linien:
            return
        n, d = min(((n, _abstand_strecke(q, *l)) for n, l in enumerate(self.f.linien)), key=lambda t: t[1])
        if d * E * self.zoom <= 10:                # höchstens 10 Bildpunkte daneben
            self.f.merken()
            del self.f.linien[n]
            self.geaendert.emit()

    # ---- Zeichnen ----
    def _poly_pfad(self, poly, schliessen=True):
        pfad = QtGui.QPainterPath()
        for n, (x, y) in enumerate(poly):
            q = self.px(x * E, y * E)
            pfad.moveTo(q) if n == 0 else pfad.lineTo(q)
        if schliessen:
            pfad.closeSubpath()
        return pfad

    def zeichne_gehaeuse(self, p):
        """Gezeichnete Gehäuse (gefüllt), Umriss in Arbeit und Vorschau der nächsten Kante."""
        for poly in self.f.gehaeuse:
            n = next((k for k, t in enumerate(self.f.teile) if t.get("poly") == poly), None)
            farbe = kz.ROT if n is None or n in self.f.konflikte else kz.FARBEN["gehaeuse"]
            fuell = QtGui.QColor(farbe)
            fuell.setAlpha(140)
            p.setPen(QtGui.QPen(farbe.darker(150), 2))
            p.setBrush(fuell)
            p.drawPath(self._poly_pfad(poly))
            if n is not None and self.f.teile[n].get("platine"):       # Platine (gestrichelt) mit Bolzen
                (x0, y0, x1, y1), bolzen = self.f.teile[n]["platine"]
                p.setPen(QtGui.QPen(QtGui.QColor(20, 90, 50), 1.5, QtCore.Qt.DashLine))
                p.setBrush(QtGui.QColor(33, 128, 71, 70))
                p.drawPolygon(QtGui.QPolygonF([self.px(x0, y0), self.px(x1, y0), self.px(x1, y1), self.px(x0, y1)]))
                p.setPen(QtCore.Qt.NoPen)
                p.setBrush(QtGui.QColor(20, 90, 50))
                for bx, by in bolzen:
                    p.drawEllipse(self.px(bx, by), 3.0, 3.0)
        if not self.f.gehaeuse_modus():
            return
        stift = QtGui.QPen(QtGui.QColor(40, 120, 220), 2.5)
        stift.setCapStyle(QtCore.Qt.RoundCap)
        if self.poly:
            p.setPen(stift)
            p.setBrush(QtCore.Qt.NoBrush)
            p.drawPath(self._poly_pfad(self.poly, schliessen=False))
        ziel = self.ziel()
        if ziel is not None:
            if self.poly:
                p.setPen(QtGui.QPen(QtGui.QColor(40, 120, 220), 2, QtCore.Qt.DashLine))
                p.drawLine(self.px(self.poly[-1][0] * E, self.poly[-1][1] * E), self.px(ziel[0] * E, ziel[1] * E))
                if len(self.poly) >= 2 and richtung_ok(ziel, self.poly[0]):     # so ließe er sich schließen
                    p.setPen(QtGui.QPen(QtGui.QColor(40, 120, 220, 120), 1, QtCore.Qt.DotLine))
                    p.drawLine(self.px(ziel[0] * E, ziel[1] * E), self.px(self.poly[0][0] * E, self.poly[0][1] * E))
            p.setPen(QtCore.Qt.NoPen)
            p.setBrush(QtGui.QColor(40, 120, 220))
            p.drawEllipse(self.px(ziel[0] * E, ziel[1] * E), 3.5, 3.5)
            if self.poly:
                p.setBrush(QtGui.QColor(40, 120, 220, 90))
                p.drawEllipse(self.px(self.poly[0][0] * E, self.poly[0][1] * E), 6, 6)   # Startpunkt

    def zeichne_eingabe(self, p, B):
        b = B // 2
        self.zeichne_gehaeuse(p)
        import anordnung
        # Teile, die ersetzt werden: gestrichelter Umriss
        p.setPen(QtGui.QPen(QtGui.QColor(200, 110, 30), 1.5, QtCore.Qt.DashLine))
        p.setBrush(QtCore.Qt.NoBrush)
        for t, _ in self.f.betroffen:
            p.drawPath(self._umriss([self.rect_px(x0 + t.x, y0 + t.y, x1 + t.x, y1 + t.y)
                                     for x0, y0, x1, y1 in anordnung.grundriss(t.params)]))
        # Mittellinien vorhandener Teile dieser Breite: dort lässt sich anschließen
        p.setPen(QtGui.QPen(QtGui.QColor(80, 80, 90), 1, QtCore.Qt.DashLine))
        for _, segs in self.f.bestand():
            for (x0, y0), (x1, y1), *_ in segs:
                p.drawLine(self.px(x0 * E, y0 * E), self.px(x1 * E, y1 * E))
        falsch = falsch_im_raster(self.f.plan_linien(), b, self.f.schritt())
        stift = QtGui.QPen(QtGui.QColor(30, 30, 35), 3)
        stift.setCapStyle(QtCore.Qt.RoundCap)
        p.setPen(stift)
        for (x0, y0), (x1, y1) in self.f.linien:
            p.drawLine(self.px(x0 * E, y0 * E), self.px(x1 * E, y1 * E))
        if falsch:
            p.setPen(QtCore.Qt.NoPen)
            p.setBrush(kz.ROT)
            for x, y in falsch:
                p.drawEllipse(self.px(x * E, y * E), 2.5, 2.5)
        # Vorschau der nächsten Strecke mit Kanalbreite
        ziel = None if self.f.gehaeuse_modus() else self.ziel()
        if ziel is not None:
            a = self.start if self.start is not None else ziel
            x0, x1 = sorted((a[0], ziel[0]))
            y0, y1 = sorted((a[1], ziel[1]))
            p.setPen(QtGui.QPen(QtGui.QColor(40, 120, 220), 1.5, QtCore.Qt.DashLine))
            p.setBrush(QtGui.QColor(40, 120, 220, 40))
            p.drawRect(self.rect_px((x0 - b) * E, (y0 - b) * E, (x1 + b) * E, (y1 + b) * E))
            stift = QtGui.QPen(QtGui.QColor(40, 120, 220), 3)
            stift.setCapStyle(QtCore.Qt.RoundCap)
            p.setPen(stift)
            p.drawLine(self.px(a[0] * E, a[1] * E), self.px(ziel[0] * E, ziel[1] * E))
            p.setBrush(QtGui.QColor(40, 120, 220))
            p.drawEllipse(self.px(ziel[0] * E, ziel[1] * E), 3.5, 3.5)

    @staticmethod
    def beschriftung(t):
        if t["art"] == "kanal":
            return kz.Flaeche.beschriftung(t)
        if t["art"] == "gehaeuse":
            return T("Gehäuse")
        return kz.SYMBOL.get(t["richtung"], "?")


# --------------------------------------------------------------------------------------
# Fenster
# --------------------------------------------------------------------------------------
class PlanFenster(kz.ZeichenFenster):
    EINSTELLUNGEN = "Planen"
    FLAECHE = PlanFlaeche
    TITEL = "Kanalverlauf planen"
    VR = True                                  # die VR-Ansicht zeigt den Plan (Seite „Planen“)
    HILFE = ("<b>Bedienung</b><br>Links klicken: Anfang, nächster Klick: Ende der Strecke (nur waagerecht oder "
             "senkrecht) – weitere Klicks zeichnen weiter<br>Doppelklick, Esc oder rechts klicken: Linienzug "
             "beenden<br>Rechts auf eine Strecke klicken: Strecke löschen<br>Strg + Mausrad: zoomen<br><br>"
             "Die Linien sind die Mitte der Kanäle. Wo sie sich treffen, entstehen Winkel, T-Stücke und "
             "Kreuzungen; ihre Arme werden so lang, wie das Druckbett erlaubt, der Stoß liegt möglichst mittig."
             "<br><br>Gestrichelte Linien: Mitte vorhandener Kanäle. Trifft eine neue Linie darauf, wird dort ein "
             "Kreuz, T-Stück oder Winkel eingefügt – auch bei anderer Breite (der Abzweig bekommt dann je Richtung "
             "die passende Breite); die vorhandenen Teile werden neu aufgeteilt."
             "<br><br><b>Gehäuse-Umriss</b><br>Links klicken: Eckpunkte setzen (waagerecht, senkrecht oder 45°)<br>"
             "Klick auf den Startpunkt oder Doppelklick: Umriss schließen – die Fläche wird zum Gehäuse<br>"
             "Rechts klicken: letzten Punkt zurücknehmen bzw. Gehäuse unter der Maus löschen<br>"
             "Kanäle, die an einer geraden Gehäusewand enden, werden dort angeschlossen."
             "<br><br>Grau: Teile, die schon auf der Platte liegen. Rot: Teile überlappen sich oder passen so nicht.")

    def __init__(self, anordnung):
        self.linien = []
        self.gehaeuse = []                    # Gehäuse-Umrisse: Listen von Eckpunkten (halbe Felder)
        self.betroffen = []                   # vorhandene Teile, die beim Übernehmen ersetzt werden
        self.gehaeuse_meldungen = []
        self._pl_merk = {}                    # Platinen-Prüfung je Umriss/Einstellung (ohne CAD, aber nicht ganz billig)
        super().__init__(anordnung)
        # Umschalter Kanal / Gehäuse-Umriss oben im linken Bereich
        g = QtWidgets.QGroupBox(T("Zeichnen"))
        f = QtWidgets.QFormLayout(g)
        knoepfe = QtWidgets.QHBoxLayout()
        self.modus_kanal = QtWidgets.QRadioButton(T("Kanal"))
        self.modus_gehaeuse = QtWidgets.QRadioButton(T("Gehäuse-Umriss"))
        self.modus_gehaeuse.setToolTip(T("Umriss eines Gehäuses zeichnen: waagerecht, senkrecht oder 45°. Klick auf "
                                         "den Startpunkt oder Doppelklick schließt ihn;\ndie Fläche darin wird zu "
                                         "einem Gehäuse in genau dieser Form (Rückwand, Wände, Deckel)."))
        self.modus_kanal.setChecked(True)
        knoepfe.addWidget(self.modus_kanal)
        knoepfe.addWidget(self.modus_gehaeuse)
        self.gehaeuse_tiefe = QtWidgets.QDoubleSpinBox()
        self.gehaeuse_tiefe.setRange(10, 300)
        self.gehaeuse_tiefe.setDecimals(1)
        self.gehaeuse_tiefe.setSuffix(" mm")
        self.gehaeuse_tiefe.setToolTip(T("Aufbautiefe der Gehäuse ohne Deckel (inkl. Rückwand)"))
        self.gehaeuse_tiefe.setValue(float(self.settings.value("gehaeuse_tiefe", 40)))
        f.addRow(knoepfe)
        f.addRow(T("Gehäusetiefe:"), self.gehaeuse_tiefe)
        self.centralWidget().widget(0).layout().insertWidget(0, g)
        self.centralWidget().widget(0).layout().insertWidget(1, self._platine_gruppe())
        self.modus_gehaeuse.toggled.connect(self._modus)
        self.gehaeuse_tiefe.valueChanged.connect(self.neu_berechnen)
        self.neu_berechnen()
        self.uebernehmen_knopf.setToolTip(T("Erst jetzt wird aus dem Plan mit der eingestellten Kanalbreite ein Satz "
                                            "Teile – sie werden an genau diese Stelle der Anordnung gesetzt.\nDer "
                                            "Plan wird danach geleert (Rückgängig holt ihn zurück)."))

    def _platine_gruppe(self):
        """Abstandsbolzen für eine Platine in den gezeichneten Gehäusen – die Lage sucht das Programm selbst."""
        g = gui.PlatinenGruppe(T("Platine im Gehäuse"))
        g.setToolTip(T("Abstandsbolzen auf der Rückwand der gezeichneten Gehäuse, auf die eine Platine geschraubt "
                       "wird.\nDie Lage sucht das Programm selbst: möglichst mittig, ohne Wände und Rastzungen.\n"
                       "„Keine Platine“ = Gehäuse ohne Bolzen. Gilt für alle Gehäuse dieses Plans."))
        try:
            st = {**skadis.PLATINE_STANDARD, **json.loads(self.settings.value("platine", "") or "{}")}
        except (TypeError, ValueError):
            st = dict(skadis.PLATINE_STANDARD)
        self.pl_gruppe = g
        f = QtWidgets.QFormLayout(g)
        self.pl_form = f

        def zahl(wert, mini, maxi, schritt, tip):
            s = QtWidgets.QDoubleSpinBox()
            s.setRange(mini, maxi)
            s.setDecimals(1)
            s.setSingleStep(schritt)
            s.setSuffix(" mm")
            s.setValue(float(wert))
            s.setToolTip(tip)
            return s

        def paar(a, b):
            w = QtWidgets.QWidget()
            h = QtWidgets.QHBoxLayout(w)
            h.setContentsMargins(0, 0, 0, 0)
            h.addWidget(a, 1)
            h.addWidget(QtWidgets.QLabel("×"))
            h.addWidget(b, 1)
            return w
        self.pl_vorlage = QtWidgets.QComboBox()
        for key, v in skadis.PLATINEN.items():
            self.pl_vorlage.addItem(T(v[0]), key)
        self.pl_vorlage.setCurrentIndex(max(0, self.pl_vorlage.findData(st["vorlage"])))
        self.pl_b = zahl(st["b"], 5, 1000, 1, T("Breite der Platine"))
        self.pl_h = zahl(st["h"], 5, 1000, 1, T("Höhe der Platine"))
        self.pl_lx = zahl(st["lx"], 1, 1000, 0.5, T("Lochabstand waagerecht (Mitte zu Mitte)"))
        self.pl_ly = zahl(st["ly"], 1, 1000, 0.5, T("Lochabstand senkrecht (Mitte zu Mitte)"))
        self.pl_groesse = paar(self.pl_b, self.pl_h)
        self.pl_abstand = paar(self.pl_lx, self.pl_ly)
        self.pl_drehung = QtWidgets.QComboBox()
        for d in (0, 90, 180, 270):
            self.pl_drehung.addItem(f"{d}°", d)
        self.pl_drehung.setCurrentIndex(max(0, self.pl_drehung.findData(int(st["drehung"]))))
        self.pl_drehung.setToolTip(T("Platine gegen den Uhrzeigersinn drehen"))
        self.pl_bolzen = zahl(st["bolzen"], 1, 200, 0.5, T("Höhe der Abstandsbolzen über der Rückwand"))
        self.pl_bef = QtWidgets.QComboBox()
        for key, v in skadis.BEFESTIGUNGEN.items():
            self.pl_bef.addItem(T(v[0]), key)
        self.pl_bef.setCurrentIndex(max(0, self.pl_bef.findData(st["befestigung"])))
        self.pl_bef.setToolTip(T("Bohrung in den Bolzen: Gewindeeinsatz zum Einschmelzen (mit dem Lötkolben), "
                                 "Kernloch für eine selbstschneidende Schraube oder Durchgangsloch mit "
                                 "Sechskantmutter, die von der Rückseite eingelassen wird (Rückwand wird dafür "
                                 "dicker)"))
        self.pl_bauteile = zahl(st["bauteile"], 0, 500, 1, T("Höchstes Bauteil über der Platine – wird gegen "
                                                               "den Deckel geprüft"))
        f.addRow(T("Vorlage:"), self.pl_vorlage)
        f.addRow(T("Platine (B × H):"), self.pl_groesse)
        f.addRow(T("Lochabstand (X × Y):"), self.pl_abstand)
        f.addRow(T("Drehung:"), self.pl_drehung)
        f.addRow(T("Bolzenhöhe:"), self.pl_bolzen)
        f.addRow(T("Befestigung:"), self.pl_bef)
        f.addRow(T("Bauteilhöhe:"), self.pl_bauteile)
        self._pl_vorlage_gewaehlt(neu=False)
        self.pl_vorlage.currentIndexChanged.connect(lambda *_: self._pl_vorlage_gewaehlt())
        g.einrichten(self.pl_vorlage, f)
        g.setChecked(bool(st.get("an", False)))
        g.toggled.connect(self.neu_berechnen)
        for sig in (self.pl_vorlage.currentIndexChanged, self.pl_drehung.currentIndexChanged,
                    self.pl_bef.currentIndexChanged):
            sig.connect(self.neu_berechnen)
        for sp in (self.pl_b, self.pl_h, self.pl_lx, self.pl_ly, self.pl_bolzen, self.pl_bauteile):
            sp.valueChanged.connect(self.neu_berechnen)
        return g

    def _pl_vorlage_gewaehlt(self, neu=True):
        key = self.pl_vorlage.currentData()
        if key not in skadis.PLATINEN:              # keine Platine
            return
        eigen = key == "eigen"
        self.pl_form.setRowVisible(self.pl_groesse, eigen)
        self.pl_form.setRowVisible(self.pl_abstand, eigen)
        if neu and not eigen:
            self.pl_bef.setCurrentIndex(max(0, self.pl_bef.findData(skadis.PLATINEN[key][4])))

    def platine(self):
        """Platinen-Parameter für die gezeichneten Gehäuse (Lage: automatisch) oder None."""
        if not getattr(self, "pl_gruppe", None) or not self.pl_gruppe.isChecked():
            return None
        return dict(vorlage=self.pl_gruppe.vorlage(), b=self.pl_b.value(), h=self.pl_h.value(),
                    lx=self.pl_lx.value(), ly=self.pl_ly.value(), dx=0.0, dy=0.0,
                    drehung=self.pl_drehung.currentData(), bolzen=self.pl_bolzen.value(),
                    befestigung=self.pl_bef.currentData(), bauteile=self.pl_bauteile.value(), auto=True)

    def gehaeuse_modus(self):
        return hasattr(self, "modus_gehaeuse") and self.modus_gehaeuse.isChecked()

    def _modus(self, *_):
        self.flaeche.modus_gewechselt()

    # ---- Zustand ----
    def daten_laden(self, s):
        try:
            self.linien = [(tuple(a), tuple(b)) for a, b in json.loads(s.value("linien", "[]") or "[]")]
        except (ValueError, TypeError):
            self.linien = []
        try:
            self.gehaeuse = [[tuple(p) for p in poly] for poly in json.loads(s.value("gehaeuse", "[]") or "[]")]
        except (ValueError, TypeError):
            self.gehaeuse = []

    def daten_speichern(self, s):
        s.setValue("linien", json.dumps(self.linien))
        s.setValue("gehaeuse", json.dumps(self.gehaeuse))
        if hasattr(self, "gehaeuse_tiefe"):
            s.setValue("gehaeuse_tiefe", self.gehaeuse_tiefe.value())
        if hasattr(self, "pl_gruppe"):
            pl = self.platine() or {}
            pl.update(vorlage=self.pl_gruppe.vorlage(), b=self.pl_b.value(), h=self.pl_h.value(),
                      lx=self.pl_lx.value(), ly=self.pl_ly.value(), drehung=self.pl_drehung.currentData(),
                      bolzen=self.pl_bolzen.value(), befestigung=self.pl_bef.currentData(),
                      bauteile=self.pl_bauteile.value(), an=self.pl_gruppe.isChecked())
            pl.pop("auto", None)
            s.setValue("platine", json.dumps(pl))

    def zustand(self):
        return (list(self.linien), [list(p) for p in self.gehaeuse]) if (self.linien or self.gehaeuse) else None

    def zustand_setzen(self, z):
        self.linien, self.gehaeuse = (list(z[0]), [list(p) for p in z[1]]) if z else ([], [])
        self.flaeche.start = None
        self.flaeche.poly = []

    # ---- vorhandene Teile ----
    def bestand(self):
        """Vorhandene Kanäle/Abzweige mit ihren Mittellinien (je Linie mit Breite): [(Teil, Linien)]."""
        out = []
        for t in self.a.teile:
            if t.neu or getattr(t, "ziel", None) is not None:      # Lage steht noch nicht fest
                continue
            segs = mittellinien(t.params, t.x, t.y)
            if segs:
                out.append((t, segs))
        return out

    def vorhandene(self):
        """Grau gezeichnete Teile: alle, die nicht ersetzt werden."""
        import anordnung
        weg = {id(t) for t, _ in self.betroffen}
        return [[(x0 + t.x, y0 + t.y, x1 + t.x, y1 + t.y) for x0, y0, x1, y1 in anordnung.grundriss(t.params)]
                for t in self.a.teile if t.variante is not None and id(t) not in weg]

    def plan_linien(self):
        """Neue Linien (eingestellte Breite) und die Mittellinien der Teile, die ersetzt werden (eigene Breite)."""
        return list(self.linien) + [l for _, segs in self.betroffen for l in segs]

    def zerlegen(self, gerade, abzweig):
        self.betroffen = betroffene(self.linien, self.bestand()) if self.linien else []
        linien = self.plan_linien()
        b = self.breite.value()
        nb = nachbarschaft(linien)
        laengen = {}

        def gerade_max(w):                            # längstes gerades Stück je Kanalbreite
            if w not in laengen:
                laengen[w] = max_felder(self.bett_b.value(), self.bett_t.value(), w, self.diagonal.isChecked())[0]
            return laengen[w]
        teile, konflikte = zerlegen_plan(nb, b, gerade_max, self.schritt(), self.platte_groesse(), abzweig,
                                         kanten_breiten(linien, b))
        if falsch_im_raster(linien, b, self.schritt()):
            konflikte = set(range(len(teile)))
        n_kanal = len(teile)
        konflikte |= self._gehaeuse_dazu(teile)

        def mm(t, n):
            """Grundriss eines Plan-Teils in mm (Gehäuse: Außenwand, Kanäle: Rasterrechtecke)."""
            if t["art"] == "gehaeuse":
                return t.get("mm", [])
            return [(c0 * E, r0 * E, (c1 + 1) * E, (r1 + 1) * E) for c0, r0, c1, r1 in t["form"]]

        def ueberlapp(a, b):
            return min(a[2], b[2]) - max(a[0], b[0]) > 0.05 and min(a[3], b[3]) - max(a[1], b[1]) > 0.05
        # Zusammenstoß mit Teilen, die liegen bleiben
        bleiben = self.vorhandene()
        for n, t in enumerate(teile):
            if any(ueberlapp(a, b) for a in mm(t, n) for rechtecke in bleiben for b in rechtecke):
                konflikte.add(n)
        # Gehäuse untereinander und mit den neuen Kanälen
        for g in range(n_kanal, len(teile)):
            for n in range(len(teile)):
                if n != g and any(ueberlapp(a, b) for a in mm(teile[g], g) for b in mm(teile[n], n)):
                    konflikte.update((g, n))
        return teile, konflikte

    def _gehaeuse_dazu(self, teile):
        """Gezeichnete Gehäuse an die Teile anhängen; Rückgabe: Indizes, die so nicht gehen (Meldungen in
        self.gehaeuse_meldungen)."""
        import anordnung
        konflikte = set()
        self.gehaeuse_meldungen = []
        W, H = self.bett_b.value() - 2 * kz.BETT_RAND, self.bett_t.value() - 2 * kz.BETT_RAND
        for poly in self.gehaeuse:
            t = gehaeuse_teil(poly)
            n = len(teile)
            teile.append(t)
            grund = []
            try:
                if not umriss_einfach(poly):
                    raise skadis.ParameterFehler(T("Gehäuse-Umriss kreuzt sich selbst."))
                bx, by = skadis.form_masse(t["umriss"])
                if not kz.passt(bx, by, W, H, self.diagonal.isChecked()):
                    raise skadis.ParameterFehler(T("Gehäuse passt nicht aufs Druckbett ({b} × {h} mm).").format(
                        b=f"{bx:.0f}", h=f"{by:.0f}"))
                if not skadis.form_loecher(t["umriss"]):
                    raise skadis.ParameterFehler(T("Gehäuse zu klein für einen Verbinder."))
                dx = min(p[0] for p in poly) * E + skadis.TEIL_SPALT / 2       # Teil-Koordinaten -> Platte
                dy = min(p[1] for p in poly) * E + skadis.TEIL_SPALT / 2
                lage = self._platine_pruefen(t["umriss"])
                if lage:                                   # zum Einzeichnen: Platine und Bolzen auf der Platte
                    cx, cy, b, h, rel = lage
                    t["platine"] = ((cx + dx - b / 2, cy + dy - h / 2, cx + dx + b / 2, cy + dy + h / 2),
                                    [(cx + dx + x, cy + dy + y) for x, y in rel])
                grund = [(a + dx, b + dy, c + dx, d + dy) for a, b, c, d in skadis.form_rechtecke(t["umriss"])]
                if not anordnung.auf_platten(grund, 0.0, 0.0, self.a.platten, 0.05):
                    raise skadis.ParameterFehler(T("Gehäuse ragt über die Lochplatte."))
                if anordnung.auf_kappe(grund, 0.0, 0.0, self.kappen()):
                    raise skadis.ParameterFehler(T("Teile liegen auf einer Wandbefestigung."))
            except skadis.ParameterFehler as e:
                konflikte.add(n)
                self.gehaeuse_meldungen.append(str(e))
            t["mm"] = grund
        return konflikte

    def _platine_pruefen(self, umriss):
        """Passt die eingestellte Platine in das Gehäuse? Sonst ParameterFehler (mit Begründung). Ohne CAD; die
        Lage im fertigen Teil sucht skadis.gehaeuse_form noch einmal mit den tatsächlichen Verbindern.
        Ergebnis: (Mitte x, Mitte y, Breite, Höhe, Bolzen relativ zur Mitte) in Teil-Koordinaten oder None."""
        pl = self.platine()
        if not pl:
            return None
        import anordnung
        g = anordnung.grund_params(self.a.editor)
        tiefe = self.gehaeuse_tiefe.value()
        k = json.dumps([umriss, pl, tiefe, g["boden"], g["platte"]])
        if k not in self._pl_merk:
            try:
                _, aussen, innen = skadis.form_konturen(umriss)
                B, H = max(p[0] for p in aussen), max(p[1] for p in aussen)
                pln = skadis.platine_normal(pl)
                skadis.platine_pruefen(pln, B, H, tiefe, g["boden"], skadis.klemmdicke(g["platte"]),
                                       skadis.form_loecher(umriss), poly=innen)
                b, h, rel = skadis.platine_geometrie(pln)
                self._pl_merk[k] = (None, (B / 2 + pln["dx"], H / 2 + pln["dy"], b, h, rel))
            except skadis.ParameterFehler as e:
                self._pl_merk[k] = (str(e), None)
        fehler, lage = self._pl_merk[k]
        if fehler:
            raise skadis.ParameterFehler(fehler)
        return lage

    def params_fuer(self, t):
        p = super().params_fuer(t)
        if t["art"] == "gehaeuse":
            p.update(umriss=t["umriss"], tiefe=self.gehaeuse_tiefe.value(), richtung=None, kabel=[],
                     platine=self.platine())
        return p

    def uebernehmen(self):
        """Wie beim Zeichnen – vorher werden die vorhandenen Teile entfernt, die im Plan neu aufgeteilt wurden.
        Gehäuse werden mit übernommen."""
        if not self.teile or self.konflikte:
            return
        weg = [t for t, _ in self.betroffen]
        for t in weg:
            if t in self.a.teile:
                self.a._actors_weg(t)
                self.a.teile.remove(t)
                if self.a.gewaehlt is t:
                    self.a.gewaehlt = None
        self.betroffen = []
        super().uebernehmen()

    def neu_berechnen(self, *_):
        if not hasattr(self, "gehaeuse_tiefe"):         # noch im Aufbau des Fensters
            return super().neu_berechnen()
        super().neu_berechnen()
        for m in dict.fromkeys(self.gehaeuse_meldungen):
            self.info.setText(self.info.text() + "<br><span style='color:#e65a50'>⚠ " + m + "</span>")
        if self.betroffen:
            self.info.setText(self.info.text() + "<br>" + T(
                "{n} vorhandene Teile werden dabei neu aufgeteilt und ersetzt (gestrichelt).").format(
                n=len(self.betroffen)))
        if falsch_im_raster(self.plan_linien(), self.breite.value(), self.schritt()):
            self.info.setText(self.info.text() + "<br><span style='color:#e65a50'>⚠ " + T(
                "Rote Punkte: Bei dieser Breite liegt der Kanal dort nicht auf ganzen Spalten/Zeilen – Raster "
                "„halbe Spalte/Zeile“ wählen oder die Linien um ein halbes Feld verschieben.") + "</span>")
