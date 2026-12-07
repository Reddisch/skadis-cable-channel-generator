"""
Kabelkanal am Skadis-Raster zeichnen (eigenes Fenster, geöffnet aus der Anordnung).

Auf einer 2D-Ansicht der Lochplatte wird der Verlauf eines Kanals angeklickt bzw. mit gedrückter Maustaste
gezogen – wahlweise in ganzen oder halben Spalten/Zeilen. Die gezeichnete Linie ist die Mittellinie des
Kanals; jeder Punkt steht für einen Block von Breite × Breite Rasterfeldern. Daraus werden automatisch Teile:
  Ecke -> Kanal-Winkel, Abzweig -> T-Stück, Kreuzung -> Kanal-Kreuzung, gerade Stücke -> Kabelkanal.
Gerade Stücke sind ganze Felder lang; Lage und Abgänge der Abzweige dürfen halbe Felder sein.
Die Arme eines Abzweigs werden so weit wie möglich zu seinen Abgängen (ein gezeichnetes T ist ein T-Stück);
begrenzt wird das nur durch die Höchstlänge (Druckbett) und – bei Armen zwischen zwei Abzweigen – durch den
Nachbarn. Was übrig bleibt und lange gerade Stücke werden in gleich lange Teile bis zur Höchstlänge geteilt.
„Auf die Lochplatte übernehmen“ setzt die Teile an genau diese Stelle der Anordnung.

Koordinaten in halben Rasterfeldern (10 mm): Punkt (i, j) = i·10 mm von links, j·10 mm von unten (wie die
Platte in der Anordnung). Ein Mittellinien-Punkt (i, j) belegt x = i .. i+B-1 und y = j-B+1 .. j (je
einschließlich, B = Kanalbreite in halben Feldern = 2 × Spalten).
"""

import json
import math

from PySide6 import QtCore, QtGui, QtWidgets

import skadis
from i18n import T

RASTER = skadis.RASTER
E = RASTER / 2                   # Zeichenraster: halbe Spalte/Zeile (mm)
RICHT = {"links": (-1, 0), "rechts": (1, 0), "oben": (0, 1), "unten": (0, -1)}
GEGEN = skadis.GEGENUEBER
SYMBOL = {"unten_rechts": "┌", "unten_links": "┐", "oben_rechts": "└", "oben_links": "┘",
          "unten": "┬", "oben": "┴", "rechts": "├", "links": "┤", None: "┼"}


# Druckbetten (Name, Breite, Tiefe in mm); None = eigene Größe. Bambu Lab H2C/H2D: Druck mit einer Düse.
DRUCKBETTEN = [("Bambu Lab A1 mini / Prusa MINI", 180, 180), ("Creality Ender-3", 220, 220),
               ("Prusa MK4 / MK3S", 250, 210), ("Prusa Core One", 250, 220),
               ("Bambu Lab A1 / P1S / X1C / X2D", 256, 256), ("Creality K1 Max", 300, 300),
               ("Bambu Lab H2C", 305, 320), ("Bambu Lab H2D", 325, 320), ("Bambu Lab H3C", 330, 320),
               ("Prusa XL", 360, 360), ("eigene Größe", None, None)]
BETT_STANDARD = 4                # 256 × 256
BETT_ALT = [0, 1, 2, 3, 4, 5, 9, 10]   # frühere Einstellung „drucker“ (Listenplatz der alten Liste) -> neuer Platz
BETT_RAND = 3.0                  # Abstand zum Rand des Druckbetts (mm, je Seite)


def passt(a, b, breite, tiefe, diagonal=False):
    """Passt ein Rechteck a × b auf das Druckbett (gerade, um 90° gedreht oder – wenn erlaubt – schräg)?"""
    if (a <= breite and b <= tiefe) or (a <= tiefe and b <= breite):
        return True
    if diagonal:
        for k in range(1, 360):                       # Winkel in Viertelgrad
            w = math.radians(k / 4)
            c, s = math.cos(w), math.sin(w)
            if a * c + b * s <= breite and a * s + b * c <= tiefe:
                return True
    return False


def max_felder(bett_breite, bett_tiefe, breite, diagonal=False):
    """Größte Teile, die auf das Druckbett passen (mit BETT_RAND Abstand): (gerade Stücke in ganzen Feldern,
    Abzweige in Feldern, auch halbe). Gerade Stücke werden senkrecht und waagerecht geprüft; Abzweige können in
    beiden Richtungen so groß werden (Hüllquadrat inkl. Wandüberstand) – schräg hilft bei ihnen kaum."""
    W, H = bett_breite - 2 * BETT_RAND, bett_tiefe - 2 * BETT_RAND
    gerade = 0
    for n in range(1, 201):
        masse = (skadis.abmessungen("kanal", breite, n * RASTER, "vertikal"),
                 skadis.abmessungen("kanal", n, breite * RASTER, "horizontal"))
        if not all(passt(a, b, W, H, diagonal) for a, b in masse):
            break
        gerade = n
    abzweig = 0
    ue = 2 * skadis.ueberstand() + 0.5
    for J in range(2 * breite, 401):                  # halbe Felder
        if not passt(J * E + ue, J * E + ue, W, H, diagonal):
            break
        abzweig = J
    return gerade, abzweig / 2


def stueck_ok(waagerecht, start, laenge, x_fest, breite):
    """Passt in ein gerades Stück (Längen/Lagen in halben Feldern) sicher ein Verbinder, egal wo es auf der Platte
    liegt? Werte aus CAD-Tests aller Lochlagen: senkrecht braucht das Langloch Abstand zu den Enden (Drehraum),
    auf halben Spalten (Breite 2) noch mehr. Gerade Stücke sind immer ganze Felder lang: waagerechte gibt es nur
    in ganzen Spalten, und senkrechte mit halber Länge (50, 70 … mm) mitteln ihre Langlöcher, ihre Kanten lägen
    dann 5 mm neben dem Raster und schlössen nie bündig an."""
    if laenge % 2:
        return False
    if waagerecht:
        return laenge >= (6 if breite == 2 and start % 2 == 1 else 4)
    return laenge >= (8 if breite == 2 and x_fest % 2 == 1 else 6)


def stuecke(waagerecht, start, laenge, x_fest, breite, laenge_max):
    """Gerades Stück in gleich lange Teile höchstens laenge_max (halbe Felder) teilen. Liste der Längen oder None,
    wenn es keine gültige Teilung gibt. Reicht es nur mit längeren Teilen, werden weniger, längere genommen."""
    einheit = 2                                      # ganze Felder
    if laenge <= 0 or laenge % einheit:
        return None
    n = laenge // einheit
    anzahl = max(1, math.ceil(laenge / max(1, laenge_max)))
    while anzahl >= 1:
        grund, rest = divmod(n, anzahl)
        if grund:
            laengen = [(grund + (1 if k < rest else 0)) * einheit for k in range(anzahl)]
            pos, ok = start, True
            for lg in laengen:
                ok = ok and stueck_ok(waagerecht, pos, lg, x_fest, breite)
                pos += lg
            if ok:
                return laengen
        anzahl -= 1
    return None


# --------------------------------------------------------------------------------------
# Zerlegung der gezeichneten Mittellinie in Teile (ohne Qt, testbar)
# --------------------------------------------------------------------------------------
def zerlegen(zellen, breite, laenge_max=10, schritt=2, platte=None, abzweig_max=None):
    """zellen: Menge von Mittellinien-Punkten (i, j) in halben Feldern; breite: Kanalbreite in Spalten;
    laenge_max: größte Länge eines geraden Stücks (ganze Felder) – längere werden geteilt; abzweig_max: größte
    Ausdehnung eines Winkels/T-Stücks/Kreuzung in beiden Richtungen (Felder, auch halbe; None = laenge_max) –
    Abgänge werden so gekürzt; schritt: 2 = Abgänge in ganzen, 1 = auch halben Feldern;
    platte: (Spalten, Zeilen) der Lochplatte oder None. Ein gerades Stück mit halber Länge wird an einem
    offenen Ende um ein halbes Feld verlängert, soweit es auf der Platte bleibt (gerade Stücke sind immer ganze
    Felder lang).
    Ergebnis: (teile, konflikte). teile = Liste von dict(art, richtung, spalten, hoehe, abgang_v, abgang_h,
    rect=(c0, r0, c1, r1), form=[Rechtecke], kern=Rechteck) – halbe Felder (einschließlich): rect umschließt
    das Teil, form ist seine echte Gestalt (bei Abzweigen Kern + Abgänge), kern die Stelle für die Beschriftung;
    konflikte = Indizes sich überlappender oder ungültiger Teile."""
    b = int(breite)
    B = 2 * b
    L = 2 * max(1, int(laenge_max))
    J = max(B, int(round(2 * (laenge_max if abzweig_max is None else abzweig_max))))
    zellen = set(zellen)

    def nachbarn(c):
        return [s for s, (dx, dy) in RICHT.items() if (c[0] + dx, c[1] + dy) in zellen]

    def ist_knoten(c):
        n = nachbarn(c)
        return len(n) >= 3 or (len(n) == 2 and GEGEN[n[0]] != n[1])

    knoten = {c: nachbarn(c) for c in zellen if ist_knoten(c)}

    # gerade Stücke: Folgen von Nicht-Knoten-Punkten entlang einer Achse
    laeufe = []
    anschluss = {}          # (Knoten, Seite) -> (Lauf, Ende "a"/"e")
    besucht = set()
    for c in sorted(zellen):
        if c in knoten or c in besucht:
            continue
        waagerecht = any(s in ("links", "rechts") for s in nachbarn(c))
        minus, plus = ("links", "rechts") if waagerecht else ("unten", "oben")
        folge = [c]
        for richtung in (minus, plus):
            dx, dy = RICHT[richtung]
            z = c
            while True:
                z = (z[0] + dx, z[1] + dy)
                if z not in zellen or z in knoten:
                    break
                if richtung == minus:
                    folge.insert(0, z)
                else:
                    folge.append(z)
        besucht.update(folge)
        a, e = folge[0], folge[-1]
        vor = (a[0] - 1, a[1]) if waagerecht else (a[0], a[1] - 1)
        nach = (e[0] + 1, e[1]) if waagerecht else (e[0], e[1] + 1)
        lauf = dict(waagerecht=waagerecht, a=a, e=e, k_a=vor if vor in knoten else None,
                    k_e=nach if nach in knoten else None, x_fest=a[0])
        if waagerecht:      # x-Bereich des geraden Stücks (ohne die Knotenblöcke)
            lauf["von"] = vor[0] + B if lauf["k_a"] else a[0]
            lauf["bis"] = nach[0] - 1 if lauf["k_e"] else e[0] + B - 1
        else:               # y-Bereich
            lauf["von"] = vor[1] + 1 if lauf["k_a"] else a[1] - B + 1
            lauf["bis"] = nach[1] - B if lauf["k_e"] else e[1]
        laeufe.append(lauf)
        if lauf["k_a"]:
            anschluss[(lauf["k_a"], plus)] = (lauf, "a")
        if lauf["k_e"]:
            anschluss[(lauf["k_e"], minus)] = (lauf, "e")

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

    fertig = set()

    def anderer_offen(lauf, ende):
        anderer = lauf["k_e"] if ende == "a" else lauf["k_a"]
        return anderer is not None and anderer not in fertig

    def frei(k, seite):
        """So lang kann der Abgang an dieser Seite des Knotens werden. Liegt am anderen Ende des Arms ein noch
        nicht behandelter Abzweig, bekommt dieser die Hälfte; der zweite nimmt den Rest."""
        if (k, seite) not in anschluss:
            return 0                                 # direkt der nächste Knoten
        lauf, ende = anschluss[(k, seite)]
        laenge = max(0, lauf["bis"] - lauf["von"] + 1)
        return laenge // 2 if anderer_offen(lauf, ende) else laenge

    def rest_ok(k, seite, n):
        """Bleibt nach einem Abgang der Länge n auf dieser Seite ein brauchbares gerades Stück (oder nichts)?"""
        if (k, seite) not in anschluss:
            return True
        lauf, ende = anschluss[(k, seite)]
        if anderer_offen(lauf, ende):
            return True                              # prüft der andere Abzweig
        von, bis = (lauf["von"] + n, lauf["bis"]) if ende == "a" else (lauf["von"], lauf["bis"] - n)
        if bis < von:
            return bis == von - 1
        von, bis = aufrunden(lauf, von, bis)
        return stuecke(lauf["waagerecht"], von, bis - von + 1, lauf["x_fest"], b, L) is not None

    teile = []
    knoten_nr = {}
    abgaenge = {}
    for k, offen in sorted(knoten.items()):
        senk = [s for s in offen if s in ("unten", "oben")]
        waag = [s for s in offen if s in ("links", "rechts")]

        # Abgänge so lang wie möglich: gleich lang auf allen Seiten einer Achse (so baut skadis.abzweig sie),
        # Teil insgesamt höchstens L groß, Reste müssen brauchbare gerade Stücke ergeben
        def abgang(seiten):
            if not seiten:
                return 0
            hoechst = max(0, min([(J - B) // len(seiten)] + [frei(k, s) for s in seiten]))
            hoechst -= hoechst % schritt
            for n in range(hoechst, -1, -schritt):
                if all(rest_ok(k, s, n) for s in seiten):
                    return n
            return hoechst
        lv, lh = abgang(senk), abgang(waag)
        for seite in offen:                          # Abgänge von den geraden Stücken abziehen
            if (k, seite) in anschluss:
                lauf, ende = anschluss[(k, seite)]
                n = lv if seite in senk else lh
                if ende == "a":
                    lauf["von"] += n
                else:
                    lauf["bis"] -= n
        fertig.add(k)
        knoten_nr[k] = len(teile)
        abgaenge[k] = (lv, lh)
        if len(offen) == 4:
            art, richtung = "kreuz", None
        elif len(offen) == 3:
            fehlt = next(s for s in RICHT if s not in offen)
            art, richtung = "t_stueck", GEGEN[fehlt]
        else:
            art, richtung = "winkel", f"{senk[0]}_{waag[0]}"
        i, j = k
        kern = (i, j - B + 1, i + B - 1, j)
        waagerecht = (i - (lh if "links" in offen else 0), kern[1], kern[2] + (lh if "rechts" in offen else 0), j)
        senkrecht = (i, kern[1] - (lv if "unten" in offen else 0), kern[2], j + (lv if "oben" in offen else 0))
        rect = (waagerecht[0], senkrecht[1], waagerecht[2], senkrecht[3])
        teile.append(dict(art=art, richtung=richtung, spalten=b, hoehe=float(b * RASTER),
                          abgang_v=float(lv * E), abgang_h=float(lh * E), rect=rect,
                          form=[waagerecht, senkrecht], kern=kern))

    ungueltig = set()
    for lauf in laeufe:
        lauf["von"], lauf["bis"] = aufrunden(lauf, lauf["von"], lauf["bis"])
        laenge = lauf["bis"] - lauf["von"] + 1
        if laenge <= 0:
            continue
        laengen = stuecke(lauf["waagerecht"], lauf["von"], laenge, lauf["x_fest"], b, L)
        if laengen is None:                          # keine gültige Teilung: ein Stück, rot markiert
            laengen = [laenge]
            ungueltig.add(len(teile))
        start = lauf["von"]
        lauf["teile"] = list(range(len(teile), len(teile) + len(laengen)))
        for stueck in laengen:
            if lauf["waagerecht"]:
                j = lauf["a"][1]
                rect = (start, j - B + 1, start + stueck - 1, j)
                teile.append(dict(art="kanal", richtung="horizontal", spalten=max(1, stueck // 2),
                                  hoehe=float(b * RASTER), abgang_v=0.0, abgang_h=0.0, rect=rect, form=[rect],
                                  kern=rect))
            else:
                i = lauf["x_fest"]
                rect = (i, start, i + B - 1, start + stueck - 1)
                teile.append(dict(art="kanal", richtung="vertikal", spalten=b, hoehe=float(stueck * E),
                                  abgang_v=0.0, abgang_h=0.0, rect=rect, form=[rect], kern=rect))
            start += stueck

    # Teile, die an ihren offenen Enden aneinander anschließen (dürfen sich berühren)
    verbunden = set()
    for lauf in laeufe:
        nr = lauf.get("teile", [])
        verbunden.update(zip(nr, nr[1:]))
        enden = [(lauf["k_a"], nr[0] if nr else None), (lauf["k_e"], nr[-1] if nr else None)]
        for k, t_nr in enden:
            if k is not None and t_nr is not None:
                verbunden.add((knoten_nr[k], t_nr))
        if not nr and lauf["k_a"] and lauf["k_e"]:
            verbunden.add((knoten_nr[lauf["k_a"]], knoten_nr[lauf["k_e"]]))
    for k, offen in knoten.items():
        for seite in offen:
            if (k, seite) not in anschluss:                  # direkt benachbarter Abzweig
                n2 = knoten_nr.get((k[0] + RICHT[seite][0], k[1] + RICHT[seite][1]))
                if n2 is not None:
                    verbunden.add((knoten_nr[k], n2))
    verbunden |= {(y, x) for x, y in verbunden}

    # Überlappung – und Berührung nicht verbundener Teile: die Wände ragen gut 1 mm über das Raster hinaus,
    # zwei Teile ohne Abstand nebeneinander (auch nur über Eck) stoßen also zusammen
    konflikte = set(ungueltig)
    for x in range(len(teile)):
        for y in range(x + 1, len(teile)):
            d = 0 if (x, y) in verbunden else 1
            if any(a[0] <= c[2] + d and c[0] <= a[2] + d and a[1] <= c[3] + d and c[1] <= a[3] + d
                   for a in teile[x]["form"] for c in teile[y]["form"]):
                konflikte.update((x, y))

    # Innenecken der Abzweige: Hat eine Achse keinen Abgang, stößt das Nachbarteil direkt an den Kern. Seine
    # Wand ragt (wie die Seitenwände der Abgänge) gut 1 mm über das Raster -> an der Ecke überlappen sie.
    def nachbar(k, seite):
        if (k, seite) not in anschluss:
            return knoten_nr.get((k[0] + RICHT[seite][0], k[1] + RICHT[seite][1]))
        lauf, ende = anschluss[(k, seite)]
        stuecke_nr = lauf.get("teile", [])
        if stuecke_nr:
            return stuecke_nr[0] if ende == "a" else stuecke_nr[-1]
        return knoten_nr.get(lauf["k_e"] if ende == "a" else lauf["k_a"])

    for k, offen in knoten.items():
        lv, lh = abgaenge[k]
        for sv in (s for s in offen if s in ("unten", "oben")):
            for sh in (s for s in offen if s in ("links", "rechts")):
                if lv and lh:
                    continue
                paar = {knoten_nr[k] if lv else nachbar(k, sv), knoten_nr[k] if lh else nachbar(k, sh)}
                paar.discard(None)
                if len(paar) == 2:
                    konflikte.update(paar)
    return teile, konflikte


def anker_mm(x, y, sp, ze, B, s):
    """Mittellinien-Punkt, dessen Block (B × B halbe Felder) dem Punkt (x, y) in mm am nächsten liegt – bei
    s = 2 nur auf ganzen Spalten/Zeilen; bleibt auf der Platte (sp × ze Felder)."""
    i = s * round((x / E - B / 2) / s)
    unten = s * round((y / E - B / 2) / s)
    i = min(max(i, 0), 2 * sp - B)
    unten = min(max(unten, 0), 2 * ze - B)
    return int(i), int(unten + B - 1)


def linie(a, b):
    """Punkte von a nach b (4er-Nachbarschaft: erst waagerecht, dann senkrecht)."""
    (x0, y0), (x1, y1) = a, b
    out = []
    sx = 1 if x1 >= x0 else -1
    for x in range(x0, x1 + sx, sx):
        out.append((x, y0))
    sy = 1 if y1 >= y0 else -1
    for y in (range(y0 + sy, y1 + sy, sy) if y1 != y0 else []):
        out.append((x1, y))
    return out


class Fuehrung:
    """Hält beim Ziehen die Zeile bzw. Spalte, damit man nicht seitlich abrutscht (2D-Fenster und VR).

    Die Richtung steht fest, sobald man ein ganzes Feld weit gezogen hat. Danach zählt nur noch die Bewegung
    entlang dieser Richtung; erst wenn man um mindestens eine Kanalbreite (B halbe Felder) quer abweicht, gilt
    das als gewolltes Abbiegen – dann entsteht an der aktuellen Stelle eine Ecke und die neue Richtung gilt."""
    ENTSCHEIDEN = 2                          # halbe Felder bis die Richtung feststeht

    def __init__(self, start, B):
        self.punkt = start                   # zuletzt gezeichneter Punkt
        self.B = B
        self.achse = None                    # None / "x" (waagerecht) / "y" (senkrecht)

    def weiter(self, c):
        """Mauspunkt c -> (Punkte, die dazukommen, geführter Endpunkt)."""
        x0, y0 = self.punkt
        dx, dy = c[0] - x0, c[1] - y0
        if self.achse is None:
            if max(abs(dx), abs(dy)) < self.ENTSCHEIDEN:
                return [], self.punkt
            self.achse = "x" if abs(dx) >= abs(dy) else "y"
        if self.achse == "x":
            if abs(dy) >= self.B:            # klar nach oben/unten abgebogen: Ecke bei der aktuellen Spalte
                punkte = linie((x0, y0), (c[0], y0)) + linie((c[0], y0), (c[0], c[1]))[1:]
                self.achse, ziel = "y", (c[0], c[1])
            else:
                ziel = (c[0], y0)
                punkte = linie((x0, y0), ziel)
        else:
            if abs(dx) >= self.B:            # klar nach links/rechts abgebogen: Ecke bei der aktuellen Zeile
                punkte = linie((x0, c[1]), (x0, y0))[::-1] + linie((x0, c[1]), (c[0], c[1]))[1:]
                self.achse, ziel = "x", (c[0], c[1])
            else:
                ziel = (x0, c[1])
                punkte = linie((x0, y0), ziel)
        self.punkt = ziel
        return punkte, ziel


def anzahl_text(halbe):
    """Länge in halben Feldern als Text: 6 -> 3, 7 -> 3½."""
    ganz, halb = divmod(halbe, 2)
    return (str(ganz) if ganz else "") + ("½" if halb else "") or "0"


# --------------------------------------------------------------------------------------
# Zeichenfläche
# --------------------------------------------------------------------------------------
FARBEN = {"kanal": QtGui.QColor(77, 140, 217), "winkel": QtGui.QColor(235, 160, 64),
          "t_stueck": QtGui.QColor(225, 120, 60), "kreuz": QtGui.QColor(200, 90, 150),
          "gehaeuse": QtGui.QColor(90, 175, 120)}
ROT = QtGui.QColor(230, 80, 70)


class Flaeche(QtWidgets.QWidget):
    geaendert = QtCore.Signal()
    RAND = 24

    def __init__(self, fenster):
        super().__init__()
        self.f = fenster
        self.zoom = 1.6                    # Bildpunkte je mm
        self.maus = None                   # Punkt unter der Maus (Anker)
        self.letztes = None                # zuletzt gezeichneter Punkt (für Umschalt+Klick)
        self.modus = None                  # "malen" / "radieren" während gedrückter Taste
        self.fuehrung = None               # hält beim Ziehen Zeile / Spalte (Fuehrung)
        self.setMouseTracking(True)
        self.setFocusPolicy(QtCore.Qt.ClickFocus)
        self.groesse_neu()

    # ---- Maßstab ----
    def platte(self):
        return self.f.platte_groesse()

    def form(self):
        """(Lochmuster, größter Zusatzrand in mm) des Plattenverbunds, siehe anordnung.PLATTEN."""
        import anordnung
        return anordnung.verbund_muster(self.f.a.platten), anordnung.verbund_rand(self.f.a.platten)

    def groesse_neu(self):
        sp, ze = self.platte()
        r = self.form()[1]
        self.setFixedSize(int((sp * RASTER + 2 * r) * self.zoom + 2 * self.RAND),
                          int((ze * RASTER + 2 * r) * self.zoom + 2 * self.RAND))
        self.update()

    def px(self, x, y):
        _, ze = self.platte()
        r = self.form()[1]
        return QtCore.QPointF(self.RAND + (r + x) * self.zoom, self.RAND + (r + ze * RASTER - y) * self.zoom)

    def rect_px(self, x0, y0, x1, y1):
        return QtCore.QRectF(self.px(x0, y1), self.px(x1, y0))

    def feld_rect(self, c0, r0, c1, r1):
        """Rechteck in halben Feldern (einschließlich) -> Bildpunkte."""
        return self.rect_px(c0 * E, r0 * E, (c1 + 1) * E, (r1 + 1) * E)

    def anker(self, pos):
        """Mittellinien-Punkt, dessen Block (Breite × Breite) der Mausposition am nächsten liegt – im Ganz-Modus
        nur auf ganzen Spalten/Zeilen."""
        sp, ze = self.platte()
        r = self.form()[1]
        x = (pos.x() - self.RAND) / self.zoom - r
        y = ze * RASTER + r - (pos.y() - self.RAND) / self.zoom
        return anker_mm(x, y, sp, ze, 2 * self.f.breite.value(), self.f.schritt())

    # ---- Maus ----
    def mousePressEvent(self, e):
        c = self.anker(e.position())
        if e.button() == QtCore.Qt.LeftButton:
            self.f.merken()
            self.modus = "malen"
            if e.modifiers() & QtCore.Qt.ShiftModifier and self.letztes is not None:
                self.f.hinzu(linie(self.letztes, c))
            else:
                self.f.hinzu([c])
        elif e.button() == QtCore.Qt.RightButton:
            self.f.merken()
            self.modus = "radieren"
            self._radieren(c)
        else:
            return
        self.letztes = c
        self.fuehrung = Fuehrung(c, 2 * self.f.breite.value())
        self.geaendert.emit()

    def mouseMoveEvent(self, e):
        c = self.anker(e.position())
        if self.modus is not None and self.fuehrung is not None:
            punkte, c = self.fuehrung.weiter(c)      # Zeile / Spalte halten
        else:
            punkte = None
        if c != self.maus:
            self.maus = c
            self.update()
        if self.modus is None or c == self.letztes or not punkte:
            return
        if self.modus == "malen":
            self.f.hinzu(punkte)
        else:
            for z in punkte:
                self._radieren(z)
        self.letztes = c
        self.geaendert.emit()

    def _radieren(self, c):
        """Radiert alle Mittellinien-Punkte, deren Block sich mit dem Block unter der Maus überschneidet."""
        B = 2 * self.f.breite.value()
        i, j = c
        self.f.zellen.difference_update({z for z in self.f.zellen if abs(z[0] - i) < B and abs(z[1] - j) < B})

    def mouseReleaseEvent(self, e):
        self.modus = None
        self.fuehrung = None

    def leaveEvent(self, e):
        self.maus = None
        self.update()

    def wheelEvent(self, e):
        if e.modifiers() & QtCore.Qt.ControlModifier:
            faktor = 1.15 if e.angleDelta().y() > 0 else 1 / 1.15
            self.zoom = min(8.0, max(0.5, self.zoom * faktor))
            self.groesse_neu()
            e.accept()
        else:
            e.ignore()

    # ---- Zeichnen ----
    @staticmethod
    def _umriss(rechtecke):
        """Eine zusammenhängende Form aus mehreren Rechtecken (ohne Trennlinien dazwischen)."""
        umriss = QtGui.QPainterPath()
        for r in rechtecke:
            stueck = QtGui.QPainterPath()
            stueck.addRect(r)
            umriss = umriss.united(stueck)
        return umriss.simplified()

    def paintEvent(self, e):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        sp, ze = self.platte()
        B = 2 * self.f.breite.value()
        p.fillRect(self.rect(), self.palette().window())
        p.setPen(QtGui.QPen(QtGui.QColor(150, 145, 135), 1))
        p.setBrush(QtGui.QColor(237, 232, 220))
        import anordnung
        flaeche = QtGui.QPainterPath()
        for platte in self.f.a.platten:                     # jede Platte des Verbunds
            p.drawRect(self.rect_px(*anordnung.platte_rechteck(platte)))
            flaeche.addRect(self.rect_px(*anordnung.platte_rechteck(platte)))
        p.setClipPath(flaeche)                              # Rasterlinien nur auf den Platten
        # Rasterlinien (halbe nur im Halb-Modus) und Langlöcher
        halb = self.f.schritt() == 1
        for n in range(1, 2 * max(sp, ze)):
            if n % 2 and not halb:
                continue
            farbe = QtGui.QColor(225, 219, 207) if n % 2 else QtGui.QColor(212, 205, 190)
            p.setPen(QtGui.QPen(farbe, 1, QtCore.Qt.DotLine))
            if n < 2 * sp:
                p.drawLine(self.px(n * E, 0), self.px(n * E, ze * RASTER))
            if n < 2 * ze:
                p.drawLine(self.px(0, n * E), self.px(sp * RASTER, n * E))
        p.setClipping(False)
        p.setPen(QtCore.Qt.NoPen)
        p.setBrush(QtGui.QColor(90, 86, 80))
        r = skadis.LOCH_B / 2 * self.zoom
        for x, y in self.f.a.loecher:
            p.drawRoundedRect(self.rect_px(x - skadis.LOCH_B / 2, y - skadis.LOCH_L / 2,
                                           x + skadis.LOCH_B / 2, y + skadis.LOCH_L / 2), r, r)
        # Kappen der Wandbefestigung
        p.setPen(QtGui.QPen(QtGui.QColor(140, 135, 125), 1))
        p.setBrush(QtGui.QColor(250, 248, 242))
        rk = 8.0 * self.zoom
        for kx, ky in self.f.kappen():
            p.drawEllipse(self.px(kx, ky), rk, rk)
        # Teile, die schon auf der Platte liegen
        p.setPen(QtGui.QPen(QtGui.QColor(110, 110, 115), 1))
        p.setBrush(QtGui.QColor(120, 125, 135, 110))
        for rechtecke in self.f.vorhandene():
            p.drawPath(self._umriss([self.rect_px(*r) for r in rechtecke]))
        # Teile aus der Zeichnung
        teile, konflikte = self.f.teile, self.f.konflikte
        schrift = p.font()
        schrift.setPointSizeF(max(6.0, min(11.0, 4.0 * self.zoom)))
        p.setFont(schrift)
        for n, t in enumerate(teile):
            farbe = ROT if n in konflikte else FARBEN[t["art"]]
            fuell = QtGui.QColor(farbe)
            fuell.setAlpha(150)
            p.setPen(QtGui.QPen(farbe.darker(150), 1.5))
            p.setBrush(fuell)
            p.drawPath(self._umriss([self.feld_rect(*r).adjusted(1.5, 1.5, -1.5, -1.5) for r in t["form"]]))
            p.setPen(QtGui.QColor(25, 25, 30))
            p.drawText(self.feld_rect(*t["kern"]), QtCore.Qt.AlignCenter, self.beschriftung(t))
        self.zeichne_eingabe(p, B)
        p.end()

    def zeichne_eingabe(self, p, B):
        """Gezeichnete Mittellinie und Block unter der Maus."""
        p.setPen(QtCore.Qt.NoPen)
        p.setBrush(QtGui.QColor(30, 30, 35, 160))
        for i, j in self.f.zellen:
            p.drawEllipse(self.px((i + B / 2) * E, (j - B / 2 + 1) * E), 2.0, 2.0)
        # Block unter der Maus
        if self.maus is not None:
            i, j = self.maus
            p.setPen(QtGui.QPen(QtGui.QColor(40, 120, 220), 2, QtCore.Qt.DashLine))
            p.setBrush(QtCore.Qt.NoBrush)
            p.drawRect(self.feld_rect(i, j - B + 1, i + B - 1, j))

    @staticmethod
    def beschriftung(t):
        if t["art"] == "kanal":
            r = t["rect"]
            if t["richtung"] == "horizontal":
                return "─ " + anzahl_text(r[2] - r[0] + 1)
            return "│ " + anzahl_text(r[3] - r[1] + 1)
        return SYMBOL.get(t["richtung"], "?")


# --------------------------------------------------------------------------------------
# Fenster
# --------------------------------------------------------------------------------------
class ZeichenFenster(QtWidgets.QMainWindow):
    EINSTELLUNGEN = "Zeichnen"                 # Name der QSettings-Gruppe
    FLAECHE = Flaeche
    TITEL = "Kabelkanal am Skadis-Raster zeichnen"
    VR = True                                  # die VR-Ansicht zeigt dieses Fenster (Kanal in VR zeichnen)
    HILFE = ("<b>Bedienung</b><br>Links klicken / ziehen: Kanal zeichnen<br>"
             "Rechts klicken / ziehen: radieren<br>Umschalt + Klick: gerade Linie vom letzten "
             "Punkt<br>Strg + Mausrad: zoomen<br><br>Grau: Teile, die schon auf der Platte "
             "liegen. Rot: Teile überlappen sich oder sind zu kurz.")

    def __init__(self, anordnung):
        super().__init__()
        self.a = anordnung
        self.settings = QtCore.QSettings("SkadisGenerator", self.EINSTELLUNGEN)
        self.setWindowTitle(T(self.TITEL))
        self.resize(1250, 850)
        self.zellen = set()
        self.verlauf = []
        self.teile, self.konflikte = [], set()

        links = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(links)
        g = QtWidgets.QGroupBox(T("Kanal"))
        f = QtWidgets.QFormLayout(g)
        self.raster = QtWidgets.QComboBox()
        self.raster.addItem(T("ganze Spalte/Zeile"), 2)
        self.raster.addItem(T("halbe Spalte/Zeile"), 1)
        self.raster.setToolTip(T("Zeichenraster: Der Kanal kann auch um halbe Spalten/Zeilen versetzt liegen, "
                                 "Abgänge von Abzweigen können halbe Felder lang sein.\nGerade Stücke bleiben ganze "
                                 "Felder lang."))
        self.breite = QtWidgets.QSpinBox()
        self.breite.setRange(2, 8)          # Abzweige brauchen mind. 2 Rasterfelder (waagerechter Abgang 40 mm)
        self.breite.setSuffix(" " + T("Spalten"))
        self.breite.setToolTip(T("Breite des Kanals in Rasterfeldern (je 20 mm) – senkrecht und waagerecht gleich"))
        self.tiefe = QtWidgets.QDoubleSpinBox()
        self.tiefe.setRange(10, 300)
        self.tiefe.setDecimals(1)
        self.tiefe.setSuffix(" mm")
        self.tiefe.setToolTip(T("Aufbautiefe ohne Deckel (inkl. Rückwand)"))
        f.addRow(T("Raster:"), self.raster)
        f.addRow(T("Breite:"), self.breite)
        f.addRow(T("Tiefe:"), self.tiefe)
        lay.addWidget(g)

        g_bett = QtWidgets.QGroupBox(T("Druckbett"))
        fb = QtWidgets.QFormLayout(g_bett)
        self.bett = QtWidgets.QComboBox()
        for name, b, t in DRUCKBETTEN:
            self.bett.addItem(T(name) if b is None else f"{name} ({b} × {t} mm)", (b, t))
        self.bett.setToolTip(T("Druckbett des 3D-Druckers: Daraus wird berechnet, wie groß ein Teil werden darf.\n"
                               "Längere gerade Stücke werden in gleich lange Teile geteilt, Abgänge von Winkeln, "
                               "T-Stücken und Kreuzungen entsprechend gekürzt."))
        self.bett_b = QtWidgets.QSpinBox()
        self.bett_t = QtWidgets.QSpinBox()
        for w in (self.bett_b, self.bett_t):
            w.setRange(60, 1000)
            w.setSuffix(" mm")
        groesse = QtWidgets.QHBoxLayout()
        groesse.addWidget(self.bett_b)
        groesse.addWidget(QtWidgets.QLabel("×"))
        groesse.addWidget(self.bett_t)
        self.diagonal = QtWidgets.QCheckBox(T("Teile auch schräg aufs Druckbett legen"))
        self.diagonal.setToolTip(T("Lange gerade Stücke dürfen diagonal auf dem Druckbett liegen – sie können dann "
                                   "deutlich länger werden."))
        self.bett_info = QtWidgets.QLabel()
        self.bett_info.setWordWrap(True)
        fb.addRow(T("Drucker:"), self.bett)
        fb.addRow(T("Größe:"), groesse)
        fb.addRow("", self.diagonal)
        fb.addRow("", self.bett_info)
        lay.addWidget(g_bett)

        self.info = QtWidgets.QLabel()
        self.info.setWordWrap(True)
        self.info.setTextFormat(QtCore.Qt.RichText)
        self.info.setStyleSheet("padding: 6px; border: 1px solid #555; border-radius: 4px;")
        lay.addWidget(self.info)

        knoepfe = QtWidgets.QHBoxLayout()
        zurueck = QtWidgets.QPushButton(T("Rückgängig"))
        zurueck.setShortcut(QtGui.QKeySequence.Undo)
        zurueck.clicked.connect(self.rueckgaengig)
        leeren = QtWidgets.QPushButton(T("Leeren"))
        leeren.clicked.connect(self.leeren)
        knoepfe.addWidget(zurueck)
        knoepfe.addWidget(leeren)
        lay.addLayout(knoepfe)
        self.uebernehmen_knopf = QtWidgets.QPushButton(T("Auf die Lochplatte übernehmen"))
        self.uebernehmen_knopf.setMinimumHeight(38)
        self.uebernehmen_knopf.setToolTip(T("Setzt die Teile an genau diese Stelle der Anordnung. Die Zeichnung wird "
                                            "danach geleert (Rückgängig holt sie zurück)."))
        self.uebernehmen_knopf.clicked.connect(self.uebernehmen)
        lay.addWidget(self.uebernehmen_knopf)
        hilfe = QtWidgets.QLabel(T(self.HILFE))
        hilfe.setWordWrap(True)
        hilfe.setStyleSheet("color: gray")
        lay.addWidget(hilfe)
        lay.addStretch(1)
        links.setMinimumWidth(300)

        self.flaeche = self.FLAECHE(self)
        self.scroll = QtWidgets.QScrollArea()
        self.scroll.setWidget(self.flaeche)
        self.scroll.setAlignment(QtCore.Qt.AlignCenter)
        import sanduhr
        self.sanduhr = sanduhr.Sanduhr(self.scroll.viewport(), T("wird berechnet …"))
        self.sanduhr.move(12, 12)
        split = QtWidgets.QSplitter()
        split.addWidget(links)
        split.addWidget(self.scroll)
        split.setStretchFactor(1, 1)
        split.setCollapsible(0, False)
        self.setCentralWidget(split)

        s = self.settings
        self.raster.setCurrentIndex(max(0, self.raster.findData(int(s.value("raster", 1)))))
        self.breite.setValue(int(s.value("breite", 2)))
        self.tiefe.setValue(float(s.value("tiefe", 25)))
        namen = [n for n, _, _ in DRUCKBETTEN]
        name = s.value("drucker_name")
        if name in namen:
            i = namen.index(name)
        else:                                                         # ältere Einstellung: Listenplatz
            try:
                i = BETT_ALT[int(s.value("drucker", BETT_STANDARD))]
            except (TypeError, ValueError, IndexError):
                i = BETT_STANDARD
        self.bett.setCurrentIndex(i)
        self.bett_b.setValue(int(s.value("bett_breite", 256)))
        self.bett_t.setValue(int(s.value("bett_tiefe", 256)))
        self.diagonal.setChecked(s.value("diagonal", "true") == "true")
        self._bett_gewaehlt()
        self.daten_laden(s)
        for w in (self.breite, self.bett_b, self.bett_t):
            w.valueChanged.connect(self.neu_berechnen)
        self.diagonal.toggled.connect(self.neu_berechnen)
        self.bett.currentIndexChanged.connect(self._bett_gewaehlt)
        self.raster.currentIndexChanged.connect(self.neu_berechnen)
        self.flaeche.geaendert.connect(self.neu_berechnen)
        self.neu_berechnen()

    # ---- Daten ----
    def _bett_gewaehlt(self, *_):
        """Standardgröße eintragen; eigene Größe frei eingeben."""
        b, t = self.bett.currentData()
        eigen = b is None
        for w in (self.bett_b, self.bett_t):
            w.setEnabled(eigen)
        if not eigen:
            for w, v in ((self.bett_b, b), (self.bett_t, t)):
                w.blockSignals(True)
                w.setValue(v)
                w.blockSignals(False)
        if hasattr(self, "flaeche"):
            self.neu_berechnen()

    def groessen(self):
        """(gerade Stücke höchstens, Abzweige höchstens) in Feldern für das eingestellte Druckbett."""
        return max_felder(self.bett_b.value(), self.bett_t.value(), self.breite.value(), self.diagonal.isChecked())

    def schritt(self):
        """2 = ganze Spalten/Zeilen, 1 = halbe."""
        return self.raster.currentData()

    def hinzu(self, punkte):
        """Punkte zeichnen. Im Ganz-Modus werden Punkte im Abstand einer ganzen Spalte/Zeile verbunden (wie
        nebeneinander angeklickte Felder)."""
        punkte = list(punkte)
        self.zellen.update(punkte)
        if self.schritt() == 2:
            for i, j in punkte:
                for dx, dy in RICHT.values():
                    if (i + 2 * dx, j + 2 * dy) in self.zellen:
                        self.zellen.add((i + dx, j + dy))

    def platte_groesse(self):
        """(Spalten, Zeilen) des umschließenden Rasters aller Platten."""
        return self.a.verbund_groesse()

    def kappen(self):
        """Mitten (mm) der Wandbefestigungs-Kappen, wenn sie in der Anordnung eingeblendet sind."""
        return getattr(self.a, "kappen", [])

    def vorhandene(self):
        """Umrisse (mm) der Teile, die schon in der Anordnung liegen: je Teil eine Liste von Rechtecken."""
        import anordnung
        out = []
        for t in self.a.teile:
            if t.variante is None:
                continue
            out.append([(x0 + t.x, y0 + t.y, x1 + t.x, y1 + t.y) for x0, y0, x1, y1 in anordnung.grundriss(t.params)])
        return out

    # Zustand der Zeichnung (in abgeleiteten Fenstern anders)
    def daten_laden(self, s):
        try:
            self.zellen = {tuple(c) for c in json.loads(s.value("punkte", "[]") or "[]")}
        except (ValueError, TypeError):
            self.zellen = set()

    def daten_speichern(self, s):
        s.setValue("punkte", json.dumps(sorted(self.zellen)))

    def zustand(self):
        return set(self.zellen)

    def zustand_setzen(self, z):
        self.zellen = set(z) if z else set()

    def zerlegen(self, gerade, abzweig):
        return zerlegen(self.zellen, self.breite.value(), gerade, self.schritt(), self.platte_groesse(), abzweig)

    def merken(self):
        self.verlauf.append(self.zustand())
        del self.verlauf[:-100]

    def rueckgaengig(self):
        if self.verlauf:
            self.zustand_setzen(self.verlauf.pop())
            self.neu_berechnen()

    def leeren(self):
        if self.zustand():
            self.merken()
            self.zustand_setzen(None)
            self.neu_berechnen()

    def neu_berechnen(self, *_):
        gerade, abzweig = self.groessen()
        self.bett_info.setText(T("Gerade Stücke bis {g} Felder ({mm} mm), Winkel/T-Stücke/Kreuzungen bis {a} × {a} "
                                 "Felder").format(g=gerade, mm=gerade * int(RASTER), a=anzahl_text(int(2 * abzweig))))
        self.teile, self.konflikte = self.zerlegen(gerade, abzweig)
        import anordnung
        auf_kappe = {n for n, t in enumerate(self.teile)
                     if anordnung.auf_kappe([(c0 * E, r0 * E, (c1 + 1) * E, (r1 + 1) * E) for c0, r0, c1, r1 in t["form"]],
                                            0.0, 0.0, self.kappen())}
        self.konflikte |= auf_kappe
        # Plattenverbund: Teile in einer Lücke zwischen den Platten passen nicht
        toleranz = skadis.ueberstand() + 0.05
        self.konflikte |= {n for n, t in enumerate(self.teile)
                           if not anordnung.auf_platten([(c0 * E, r0 * E, (c1 + 1) * E, (r1 + 1) * E)
                                                         for c0, r0, c1, r1 in t["form"]], 0.0, 0.0,
                                                        self.a.platten, toleranz)}
        anzahl = {}
        for t in self.teile:
            anzahl[t["art"]] = anzahl.get(t["art"], 0) + 1
        namen = (("kanal", "Kabelkanal (gerade)"), ("winkel", "Kanal-Winkel"), ("t_stueck", "Kanal-T-Stück"),
                 ("kreuz", "Kanal-Kreuzung"), ("gehaeuse", "Gehäuse"))
        zeilen = [f"{anzahl[a]} × {T(text)}" for a, text in namen if a in anzahl]
        if not zeilen:
            text = T("Noch nichts gezeichnet.")
        else:
            text = "<b>" + T("{n} Teile").format(n=len(self.teile)) + "</b><br>" + "<br>".join(zeilen)
        if self.konflikte - auf_kappe:
            text += "<br><span style='color:#e65a50'>⚠ " + T(
                "Rot markierte Teile überlappen sich oder passen so nicht: gerade Stücke brauchen Platz für einen "
                "Verbinder (senkrecht etwa 3, waagerecht 2 Felder) und sind ganze Felder lang – Linien weiter "
                "auseinander, länger oder um ein halbes Feld anders zeichnen.") + "</span>"
        if auf_kappe:
            text += "<br><span style='color:#e65a50'>⚠ " + T("Teile liegen auf einer Wandbefestigung.") + "</span>"
        self.info.setText(text)
        self.uebernehmen_knopf.setEnabled(bool(self.teile) and not self.konflikte)
        self.flaeche.update()
        planen = getattr(self.a, "vr_planen", None) if self.VR else None    # VR-Ansicht auf neuen Stand
        if planen is not None:
            planen()

    def uebernehmen(self):
        if not self.teile or self.konflikte:
            return
        liste = []
        for t in self.teile:
            p = self.params_fuer(t)
            c0, r0, c1, r1 = t["rect"]
            liste.append((p, ((c0 + c1 + 1) * E / 2, (r0 + r1 + 1) * E / 2)))
        self.a.aus_zeichnung(liste)
        self.merken()
        self.zustand_setzen(None)
        self.neu_berechnen()

    def params_fuer(self, t):
        """Teilparameter für die Anordnung aus einem gezeichneten Teil."""
        p = {k: t[k] for k in ("art", "richtung", "spalten", "hoehe", "abgang_v", "abgang_h")}
        p["tiefe"] = self.tiefe.value()
        return p

    def showEvent(self, e):
        super().showEvent(e)
        self.flaeche.groesse_neu()

    def speichern(self):
        s = self.settings
        s.setValue("raster", self.schritt())
        s.setValue("breite", self.breite.value())
        s.setValue("tiefe", self.tiefe.value())
        s.setValue("drucker_name", DRUCKBETTEN[self.bett.currentIndex()][0])
        s.setValue("bett_breite", self.bett_b.value())
        s.setValue("bett_tiefe", self.bett_t.value())
        s.setValue("diagonal", "true" if self.diagonal.isChecked() else "false")
        self.daten_speichern(s)

    def closeEvent(self, e):
        self.speichern()
        super().closeEvent(e)
