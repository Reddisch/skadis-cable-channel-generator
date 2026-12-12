"""
IKEA Skadis – modulare Kabelkanäle und Gehäuse mit Klick-Deckel  (STEP-Export)

Koordinaten (Einbaulage):  X = Breite (waagerecht an der Wand)
                           Y = Höhe   (senkrecht an der Wand)
                           Z = Tiefe  (von der Lochplatte weg, Z=0 liegt auf der Skadis-Platte)

Die Rückwand trägt Langlöcher im Skadis-Raster (5 x 15 mm, senkrecht, Spaltenabstand 20 mm,
in einer Spalte 40 mm Abstand, benachbarte Spalten um 20 mm versetzt). Die Haltestopfen
werden von innen durch Rückwand und Lochplatte gesteckt, danach wird der Deckel aufgeklipst.

Beispiele:
  python skadis.py kanal    --spalten 2 --hoehe 200 --tiefe 25 --richtung vertikal
  python skadis.py kanal    --spalten 6 --hoehe 40  --tiefe 25 --richtung horizontal
  python skadis.py gehaeuse --spalten 5 --hoehe 120 --tiefe 40 --kabel unten:14x8 --lueftung
  python skadis.py winkel   --spalten 2 --hoehe 40  --richtung unten_rechts
  python skadis.py t_stueck --spalten 2 --hoehe 40  --richtung unten --laenge-senkrecht 20 --laenge-waagerecht 40
  python skadis.py kreuz    --spalten 2 --hoehe 40  --laenge-senkrecht 20 --laenge-waagerecht 20

Winkel / T-Stück / Kreuzung: Breite der Abgänge: senkrecht = Spalten, waagerecht = Höhe (mm).
  Länge der Abgänge (mm): senkrecht ab Ober-/Unterkante des waagerechten Kanals, waagerecht ab Rasterkante
  des senkrechten Kanals – Vielfache von 20 mm -> der nächste Kanal schließt im Skadis-Raster an.
  Winkel  --richtung unten_rechts|unten_links|oben_rechts|oben_links  (die beiden offenen Seiten)
  T-Stück --richtung unten|oben|links|rechts  (Richtung des Abzweigs; die gegenüberliegende Seite ist Wand)
  Kreuzung: alle vier Seiten offen

Ausgabe: ordner "ausgabe/" – <name>_unterteil.step und <name>_deckel.step,
beide bereits in Drucklage (Unterteil auf der Rückwand, Deckel auf der Oberseite).
"""

import argparse
import math
import os
import threading

import cadquery as cq

import i18n

tr = i18n.T     # Übersetzung (T ist in diesem Modul die Tiefe)
_z = i18n.zahl  # Dezimalkomma


# CadQuery/OpenCascade ist nicht threadsicher (u.a. der Selektor-Parser): jede Geometrie-Berechnung aus einem
# Hintergrund-Thread (Vorschau, Anordnung) und jeder Export laufen unter dieser Sperre.
CAD_LOCK = threading.RLock()


class ParameterFehler(ValueError):
    """Ungültige Eingabe (Meldung ist für den Benutzer gedacht)."""

# --------------------------------------------------------------------------------------
# Feste Maße (bei Bedarf hier anpassen)
# --------------------------------------------------------------------------------------
RASTER = 20.0            # Skadis Spaltenabstand / halber Lochabstand in der Spalte
LOCH_B = 5.0             # Langloch Breite  (Skadis: 5 mm)
LOCH_L = 15.0            # Langloch Länge   (Skadis: 15 mm)
LOCH_SPIEL = 0.3         # Zugabe auf Langloch-Breite/-Länge (Drucktoleranz)
TEIL_SPALT = 0.4         # Teile werden um diesen Betrag kleiner als n*20 mm -> lückenlos aneinander setzbar

WAND = 2.0               # Wandstärke
RADIUS = 1.5             # Außenradius der senkrechten Kanten
DECKEL = 2.0             # Deckelstärke
DECKEL_FASE = 0.6        # Fase an der Deckeloberkante

# Schnappverbindung (Profil quer zur Wand, Maße in mm)
WULST = 0.8              # Rastwulst an der Wand-Innenseite (ragt nach innen)
NASE = 0.8               # Rastnase an der Deckelzunge (ragt nach außen)
ZUNGE = 1.2              # Zungendicke (federnd)
SPIEL = 0.2              # Luft zwischen Zunge und Wulst-Spitze
WULST_ABSTAND = 8.0      # Abstand Wand-Oberkante -> Oberkante Wulst (bestimmt die Federlänge)
ZUNGE_FASE = 1.2         # 45°-Fase (Verstärkung) innen an der Zungenwurzel
SEG_MAX = 25.0           # max. Länge eines Zungen-Segments
SEG_LUECKE = 6.0         # Lücke zwischen Zungen-Segmenten
ZUNGE_ECK = WULST + SPIEL + ZUNGE + ZUNGE_FASE + 1.0   # Abstand der Zungen zu Innenecken
ZUNGE_RAND = 2.0         # Abstand der Zungen zum offenen Ende

# Abgeleitete Höhen relativ zur Wand-Oberkante T (nach unten positiv)
D_WULST = WULST_ABSTAND + WULST                       # Spitze des Wulstes
D_NASE = D_WULST + (WULST - SPIEL) + 0.1              # Spitze der Nase (0.1 mm Spiel -> kein Klappern, kein Klemmen)
D_ZUNGE = D_NASE + NASE + 0.6                         # Zungenende
MIN_FREI = D_ZUNGE + 2.0                              # min. Innentiefe über der Rückwand

# Verbinder (vermessen aus Verbinder.stl): I-Form, Flansch wird durchs Langloch gesteckt und um 90° gedreht
PLATTE = 5.0             # Dicke der Skadis-Lochplatte
STEG_L = 6.8             # Steglänge zwischen den Flanschen (= Lochplatte + Klemmdicke Rückwand)
STEG_D = 5.0             # Steg ist rund (Ø 5) -> dreht im 5er Langloch
STEG_H = 4.95            # Flanschbreite (Druckhöhe des Verbinders)
FLANSCH_L = 15.0         # Flanschlänge (passt längs durchs 15er Langloch)
FLANSCH_INNEN = 3.0      # dünner Flansch: liegt im Bauteil, unter der Abdeckung (Drehradius 7,72 mm)
FLANSCH_AUSSEN = 3.85    # dicker Flansch: hinter der Lochplatte

# Abdeckung / Verriegelung (vermessen aus Abdeckung_Verbinder.3mf): Scheibe mit Nut für den Flansch,
# zwei Zapfen greifen ins Langloch beidseits des Stegs -> Verbinder kann nicht zurückdrehen und sitzt mittig
ABD_D = 17.5             # Scheibendurchmesser
ABD_H = 3.8              # Scheibenhöhe
NUT_B, NUT_H = 5.0, 3.2  # Nut auf der Unterseite (nimmt den 3-mm-Flansch auf)
ZAPFEN_B = 4.96          # Zapfenbreite (quer zum Langloch)
ZAPFEN_Y = (2.5, 7.48)   # Zapfen von/bis Mitte Langloch (je Seite)
ZAPFEN_L = 7.8           # Zapfenlänge unter der Scheibe
FREI_R = ABD_D / 2 + 0.3  # Freiraum um die Abdeckung (Mulde in der Rückwand, liegt ganz innerhalb der Wände)
KLEMM_SPIEL = 0.1        # Rückwand an der Verbinderstelle so viel dünner -> Verbinder lässt sich drehen

# Eckstützen (Abzweige): an Innenecken, an denen die Wand zu kurz für eine Rastzunge ist (kurze Abgänge),
# steht eine Stütze mit Loch, in das ein Stift am Deckel greift (Deckel liegt auf, kann nicht verrutschen).
ECK_STUETZE = 6.0        # Kantenlänge der quadratischen Stütze
STIFT_D = 3.0            # Stift am Deckel
STIFT_LOCH = 3.1         # Loch in der Stütze (bei Bedarf enger -> Stift klemmt)
STIFT_L = 4.0            # Stiftlänge

RICHTUNGEN = {
    "kanal": ["vertikal", "horizontal"],
    "winkel": ["unten_rechts", "unten_links", "oben_rechts", "oben_links"],
    "t_stueck": ["unten", "oben", "links", "rechts"],
    "kreuz": [None],
    "gehaeuse": [None],
}
ABZWEIGE = ("winkel", "t_stueck", "kreuz")
SEITEN = ["links", "rechts", "unten", "oben"]
GEGENUEBER = {"links": "rechts", "rechts": "links", "unten": "oben", "oben": "unten"}


def offene_seiten(art, richtung=None):
    """Offene Seiten (dort schließt der nächste Kanal an)."""
    if art == "gehaeuse":
        return []
    if art == "kreuz":
        return list(SEITEN)
    if richtung is None:
        richtung = RICHTUNGEN[art][0]
    if richtung not in RICHTUNGEN.get(art, []):
        raise ParameterFehler(tr("Richtung '{r}' passt nicht zu '{art}' ({moegl}).").format(
            r=richtung, art=art, moegl=", ".join(str(x) for x in RICHTUNGEN.get(art, []))))
    if art == "kanal":
        return ["unten", "oben"] if richtung == "vertikal" else ["links", "rechts"]
    if art == "winkel":
        return richtung.split("_")
    return [w for w in SEITEN if w != GEGENUEBER[richtung]]      # T-Stück: alles außer der Wand gegenüber dem Abzweig


def waende_von(art, richtung=None, spalten=2, hoehe=40.0, abgang_v=0.0, abgang_h=0.0):
    """Wände, an denen Kabelöffnungen möglich sind. Bei Abzweigen auch die Flanken der Abgänge
    (dafür werden Spalten, Höhe und Abgangslängen gebraucht)."""
    if art in ABZWEIGE:
        try:
            lay = abzweig_layout(art, richtung, spalten, hoehe, abgang_v, abgang_h)
        except ParameterFehler:
            return []
        return [w for w in SEITEN if any(f[0] == w and f[3] - f[2] >= 5.0 for f in lay["flaechen"])]
    offen = offene_seiten(art, richtung)
    return [w for w in SEITEN if w not in offen]


def zugabe_x():
    """Verbreiterung je Seitenwand, damit der Freiraum der äußeren Lochspalte ganz innerhalb der Wand liegt."""
    return max(0.0, WAND + FREI_R - (RASTER / 2 - TEIL_SPALT / 2))


def ueberstand():
    """So weit ragt eine Seitenwand über die Rasterlinie hinaus (Zugabe abzüglich halbem Teilspalt).
    Senkrechte Kanäle: links/rechts, waagerechte Kanäle und waagerechte Abgänge: oben/unten."""
    return zugabe_x() - TEIL_SPALT / 2


def hoehe_aussen(art, hoehe, richtung=None):
    """Tatsächliche Höhe eines Teils. Waagerechte Kanäle sind so hoch wie ein senkrechter Kanal derselben
    Rasterzahl breit ist (Wände ragen oben/unten um ueberstand() über das Raster) – immer die größere Variante."""
    if art == "kanal" and richtung == "horizontal":
        return hoehe + 2 * ueberstand()
    return hoehe


def abmessungen(art, spalten, hoehe, richtung=None, abgang_v=0.0, abgang_h=0.0):
    """Außenmaße (B, H) des Teils in der Wandebene."""
    if art in ABZWEIGE:
        lay = abzweig_layout(art, richtung, spalten, hoehe, abgang_v, abgang_h)
        x0, y0, x1, y1 = lay["bbox"]
        return x1 - x0, y1 - y0
    return aussenbreite(art, spalten, richtung)[0], hoehe_aussen(art, hoehe, richtung)


def aussenbreite(art, spalten, richtung=None):
    """Außenbreite B und Verschiebung der Lochspalten (links) in X.
    Abzweige: Breite des senkrechten Abgangs (wie ein senkrechter Kanal)."""
    if art in ABZWEIGE:
        return spalten * RASTER - TEIL_SPALT + 2 * zugabe_x(), zugabe_x()
    w = waende_von(art, richtung)
    zl = zugabe_x() if "links" in w else 0.0
    zr = zugabe_x() if "rechts" in w else 0.0
    return spalten * RASTER - TEIL_SPALT + zl + zr, zl


def klemmdicke(platte=PLATTE):
    """Dicke der Rückwand an den Verbinderstellen."""
    return STEG_L - platte - KLEMM_SPIEL


# --------------------------------------------------------------------------------------
# Hilfsfunktionen
# --------------------------------------------------------------------------------------
def prisma(profil_uz, laenge):
    """Profil in (u, z) – u = Abstand nach innen von der Wand-Innenfläche – entlang +Y extrudiert (0..laenge)."""
    wp = cq.Workplane("XZ").polyline(profil_uz).close().extrude(laenge)
    bb = wp.val().BoundingBox()
    return wp.translate((0, -bb.ymin, 0))  # Extrusionsrichtung von XZ ist -Y -> auf 0..laenge schieben


def an_flaeche(solid, wand, pos0, laenge, c):
    """Setzt ein mit prisma() erzeugtes Teil an eine Wand-Innenfläche.
    wand: 'links'|'rechts'|'unten'|'oben' (Lage der Wand zum Innenraum); c = Koordinate der Innenfläche
    (x bzw. y); pos0 = Startkoordinate entlang der Wand (y bzw. x)."""
    if wand == "links":
        return solid.translate((c, pos0, 0))
    if wand == "rechts":
        return solid.rotate((0, 0, 0), (0, 0, 1), 180).translate((c, pos0 + laenge, 0))
    if wand == "unten":
        return solid.rotate((0, 0, 0), (0, 0, 1), 90).translate((pos0 + laenge, c, 0))
    if wand == "oben":
        return solid.rotate((0, 0, 0), (0, 0, 1), -90).translate((pos0, c, 0))
    raise ValueError(wand)


def an_wand(solid, wand, pos0, laenge, B, H):
    """Wie an_flaeche(), für die Außenwände eines rechteckigen Teils B x H."""
    c = {"links": WAND, "rechts": B - WAND, "unten": WAND, "oben": H - WAND}[wand]
    return an_flaeche(solid, wand, pos0, laenge, c)


def wulst_profil(T):
    zs = T - D_WULST
    return [(-0.5, zs - WULST - 0.5), (0, zs - WULST), (WULST, zs), (0, zs + WULST), (-0.5, zs + WULST + 0.5)]


def zungen_profil(T):
    u0 = WULST + SPIEL                 # Außenfläche der Zunge
    zn = T - D_NASE                    # Spitze der Nase
    zende = T - D_ZUNGE
    return [
        (u0 + ZUNGE + ZUNGE_FASE, T + DECKEL / 2),
        (u0, T + DECKEL / 2),
        (u0, zn + NASE),
        (u0 - NASE, zn),
        (u0, zn - NASE),
        (u0, zende),
        (u0 + ZUNGE, zende),
        (u0 + ZUNGE, T - ZUNGE_FASE),          # Fase an der Wurzel (Innenseite)
        (u0 + ZUNGE + ZUNGE_FASE, T),
    ]


def segmente(start, ende):
    """Teilt die Strecke start..ende in Zungen-Segmente."""
    nutz = ende - start
    if nutz < 8:
        return []
    n = max(1, math.ceil((nutz + SEG_LUECKE) / (SEG_MAX + SEG_LUECKE)))
    l = (nutz - (n - 1) * SEG_LUECKE) / n
    return [(start + i * (l + SEG_LUECKE), l) for i in range(n)]


def loch_versatz(versatz_x=0.0, versatz_y=0.0):
    """Verschiebung des Teils auf der Lochplatte (mm, + = nach rechts / oben, z.B. 10 = halbe Spalte/Zeile)
    -> Verschiebung des Lochmusters im Teil (hx in [0, 20), hy in [0, 40)).
    Im Skadis-Raster sind Nachbarspalten um eine Zeile versetzt: eine ganze Spalte entspricht einer ganzen Zeile."""
    hx, hy = -versatz_x, -versatz_y
    k = math.floor(hx / RASTER + 1e-9)
    hx -= k * RASTER
    hy += k * RASTER
    return round(hx, 6) % RASTER, round(hy % (2 * RASTER), 6) % (2 * RASTER)


def _paritaet_waehlen(je_par):
    """je_par: Lochliste je Parität (0, 1) -> Parität mit den meisten Löchern (bei Gleichstand 0)."""
    return 0 if len(je_par[0]) >= len(je_par[1]) else 1


def langloch_positionen(B, H, x_min, x_max, y_min, y_max, spalten, x_off=0.0, y_phase=None, sperr=(),
                        versatz=(0.0, 0.0)):
    """Skadis-Raster: Punkte (x=10+20j, y=10+20m) mit (j+m) gerade bzw. ungerade.
    Es wird die Parität mit den meisten Löchern gewählt, danach wird das Muster zentriert.
    y_phase: Verschiebung (mod 20) fest vorgeben -> gleiche Rasterlage wie ein anschließender Kanal.
    sperr: Rechtecke (x0, y0, x1, y1), die der Freiraum (FREI_R) um ein Loch nicht berühren darf.
    versatz: (hx, hy) aus loch_versatz() – Muster des Standards um hx/hy im Teil verschoben. Die Lage zur
    Teilkante bleibt dabei fest (frei zentriert würde es sonst wieder auf den Standard zurückrutschen)."""
    hl = (LOCH_L + LOCH_SPIEL) / 2
    hb = (LOCH_B + LOCH_SPIEL) / 2
    m_max = int(H // RASTER) + 2
    eps = 1e-6

    def passt(px, py):
        if not (px - hb >= x_min - eps and px + hb <= x_max + eps
                and py - hl >= y_min - eps and py + hl <= y_max + eps):
            return False
        for rx0, ry0, rx1, ry1 in sperr:
            dx = max(rx0 - px, 0, px - rx1)
            dy_ = max(ry0 - py, 0, py - ry1)
            if dx * dx + dy_ * dy_ < (FREI_R - eps) ** 2:
                return False
        return True

    def bestes(pts, dys):
        """Lage mit den meisten Löchern, bei Gleichstand die symmetrischste -> (Punkte, dy)."""
        kand = []
        for dy in dys:
            p2 = [(px, py + dy) for px, py in pts if passt(px, py + dy)]
            if p2:
                ymin_ = min(p[1] for p in p2) - hl
                ymax_ = max(p[1] for p in p2) + hl
                asym = abs((ymin_ - y_min) - (y_max - ymax_))
                kand.append((len(p2), -asym, dy, p2))
        if not kand:
            return [], None
        kand.sort(key=lambda k: (k[0], k[1]), reverse=True)
        return kand[0][3], kand[0][2]

    def roh(par, j_von, j_bis, hx=0.0):
        return [(x_off + RASTER / 2 + j * RASTER - TEIL_SPALT / 2 + hx, RASTER / 2 + m * RASTER)
                for j in range(j_von, j_bis) for m in range(-1, m_max) if (j + m) % 2 == par]

    std, std_dy, std_par = [], None, 0
    for par in (0, 1):
        pts = roh(par, 0, spalten)
        if not pts:
            continue
        # Muster vertikal verschieben (horizontal liegt es durch das 20-mm-Raster bereits mittig)
        ys = sorted({p[1] for p in pts})
        # Kandidaten: grobes Raster + exakt zentrierte Lagen für jede Zeilenspanne (ya..yb)
        mitte = (y_min + y_max) / 2
        dys = {k * 0.5 for k in range(-int(RASTER * 2), int(RASTER * 2) + 1)}
        dys |= {round(mitte - (ya + yb) / 2, 6) for ya in ys[:3] for yb in ys if yb >= ya}
        if y_phase is not None:
            dys = {y_phase + k * RASTER for k in range(-3, 4)}
        p2, dy = bestes(pts, dys)
        if len(p2) > len(std):
            std, std_dy, std_par = p2, dy, par
    hx, hy = versatz
    if (abs(hx) < 1e-9 and abs(hy) < 1e-9) or not std:
        return std
    # verschoben: gleiche Parität, Spalten um hx versetzt (eine Spalte mehr auf jeder Seite möglich),
    # dy um hy (+ Vielfache von 40 mm = gleiche Lochreihe) verschoben
    return bestes(roh(std_par, -1, spalten + 1, hx), {std_dy + hy + k * 2 * RASTER for k in range(-3, 3)})[0]


def angeschnittene_loecher(pts, bbox, passt):
    """Weitere Langlöcher im selben Raster wie pts, die nur an offenen Enden/Ausgängen liegen und dort nicht
    vollständig ins Teil passen (oder zu nah am Ende sitzen). passt(px, py) prüft die gelockerte Bedingung.
    Zwei aneinandergesetzte Teile ergänzen sich dort zu einem ganzen Langloch."""
    if not pts:
        return []
    x0, y0 = pts[0]
    bx0, by0, bx1, by1 = bbox
    vorhanden = {(round(x, 3), round(y, 3)) for x, y in pts}
    neu = []
    for i in range(math.floor((bx0 - RASTER - x0) / RASTER), math.ceil((bx1 + RASTER - x0) / RASTER) + 1):
        for j in range(math.floor((by0 - RASTER - y0) / RASTER), math.ceil((by1 + RASTER - y0) / RASTER) + 1):
            if (i + j) % 2:
                continue
            px, py = round(x0 + i * RASTER, 6), round(y0 + j * RASTER, 6)
            if (round(px, 3), round(py, 3)) not in vorhanden and passt(px, py):
                neu.append((px, py))
    return neu


def loecher_schneiden(teil, pts, boden, klemm):
    """Langlöcher + runde Freiräume (Mulde in der Rückwand bis auf Klemmdicke) für Verbinder/Abdeckung."""
    if not pts:
        return teil
    teil = langloecher(teil, pts, boden)
    return teil.cut(cq.Workplane("XY").workplane(offset=klemm).pushPoints(pts).circle(FREI_R).extrude(ABD_H + 0.4))


def langloecher(teil, pts, boden):
    if not pts:
        return teil
    cutter = (
        cq.Workplane("XY")
        .workplane(offset=-1)
        .pushPoints(pts)
        .slot2D(LOCH_L + LOCH_SPIEL, LOCH_B + LOCH_SPIEL, angle=90)
        .extrude(boden + 2)
    )
    return teil.cut(cutter)


def parse_kabel(spec):
    """'unten:14x8' oder 'links:20x10@40'  (Breite x Höhe ab Rückwand, @ = Mittelpunkt entlang der Wand)."""
    wand, rest = spec.split(":")
    pos = None
    if "@" in rest:
        rest, pos = rest.split("@")
        pos = float(pos)
    w, h = (float(v) for v in rest.lower().split("x"))
    return wand.strip().lower(), w, h, pos


# --------------------------------------------------------------------------------------
# Bauteile
# --------------------------------------------------------------------------------------
def y_phase_waagerecht():
    """Lochlage eines waagerechten Kanals im Teil: Löcher auf den Rasterlinien (Vielfache von 20 mm ab der
    Rasterkante, die um ueberstand() über der Unterkante liegt) – wie bei senkrechten Kanälen, deren Löcher
    20 mm-weise ab dem Kanalende sitzen. Als y_phase für langloch_positionen."""
    return round((ueberstand() - RASTER / 2) % RASTER, 6)


def y_phase_kanal(H):
    """Rasterlage (Verschiebung mod 20, bezogen auf die Rasterkante) eines waagerechten Kanals mit Rasterhöhe H –
    Winkel/T-Stück übernehmen sie, damit der waagerechte Kanal bündig anschließt."""
    hl = (LOCH_L + LOCH_SPIEL) / 2
    my = WAND + FREI_R
    ha = hoehe_aussen("kanal", H, "horizontal")
    pts = langloch_positionen(2 * RASTER, ha, 3.0, 2 * RASTER - 3.0, my - hl, ha - my + hl, 2,
                              y_phase=y_phase_waagerecht())
    if not pts:
        raise ParameterFehler(tr("Höhe zu klein für einen waagerechten Kanal – mindestens {h} mm.").format(
            h=_z(f"{2 * my - 2 * ueberstand():.1f}")))
    return round((pts[0][1] - ueberstand() - RASTER / 2) % RASTER, 6)


def _pts_gerade(art, spalten, B, H, x_off, waende, versatz, richtung):
    """Langloch-Mitten (= Verbinder) eines Kanals oder Gehäuses."""
    hb, hl = (LOCH_B + LOCH_SPIEL) / 2, (LOCH_L + LOCH_SPIEL) / 2
    mx = my = WAND + FREI_R            # Freiraum der Abdeckung ganz innerhalb der Wände
    rand_offen = 3.0                   # Abstand Langloch-Ende zum offenen Kanalende
    return langloch_positionen(
        B, H,
        mx - hb if "links" in waende else rand_offen,
        B - mx + hb if "rechts" in waende else B - rand_offen,
        my - hl if "unten" in waende else rand_offen,
        H - my + hl if "oben" in waende else H - rand_offen,
        spalten, x_off, versatz=versatz,
        y_phase=y_phase_waagerecht() if art == "kanal" and richtung == "horizontal" else None,
    )


def verbinder_lagen(art, spalten, hoehe, richtung=None, versatz_x=0.0, versatz_y=0.0):
    """Verbinder-Lagen und Außenmaße (B, H) eines Kanals oder Gehäuses – ohne CAD (schnell)."""
    if richtung not in RICHTUNGEN[art]:
        richtung = RICHTUNGEN[art][0]
    B, x_off = aussenbreite(art, spalten, richtung)
    H = hoehe_aussen(art, hoehe, richtung)
    return _pts_gerade(art, spalten, B, H, x_off, waende_von(art, richtung), loch_versatz(versatz_x, versatz_y),
                       richtung), (B, H)


def bauteil(art, spalten, hoehe, tiefe, boden, richtung=None, kabel=(), lueftung=False, platte=PLATTE,
            abgang_v=0.0, abgang_h=0.0, versatz_x=0.0, versatz_y=0.0, angeschnitten=False, platine=None,
            anschluesse=(), umriss=None):
    """Unterteil, Deckel, Langloch-Positionen und Außenmaße (B, H, T).
    platine: nur Gehäuse – dict wie PLATINE_STANDARD (Abstandsbolzen für eine Platine auf der Rückwand).
    dx/dy = Lage der Platinenmitte relativ zur Gehäusemitte.
    angeschnitten: zusätzlich unvollständige Langlöcher an offenen Enden/Ausgängen (ohne Verbinder; zwei
    aneinandergesetzte Teile ergänzen sich zu einem ganzen Langloch). Die Liste der Verbinder bleibt gleich.
    abgang_v / abgang_h: Länge der senkrechten / waagerechten Abgänge (nur Winkel, T-Stück, Kreuzung).
    versatz_x / versatz_y: Teil auf der Lochplatte verschieben (mm, + = rechts / oben; 10 = halbe, 20 = ganze
    Spalte bzw. Zeile) – die Langlöcher wandern im Teil entsprechend mit.
    anschluesse: nur Gehäuse – Kanalenden, die an eine Wand stoßen (siehe kanal_anschluss); das Gehäuse wird dort
    ausgeschnitten, damit das Kanalende hineinpasst, und bekommt einen Durchgang für die Kabel."""
    if art not in RICHTUNGEN:
        raise ParameterFehler(tr("Unbekannte Art '{art}'.").format(art=art))
    if richtung not in RICHTUNGEN[art]:
        richtung = RICHTUNGEN[art][0]
    B, x_off = aussenbreite(art, spalten, richtung)
    H = hoehe_aussen(art, hoehe, richtung)
    T = tiefe
    if art == "gehaeuse" and platine:        # Muttern in der Rückseite: Rückwand mindestens so dick wie nötig
        boden = max(boden, rueckwand_min(platine))
    versatz = loch_versatz(versatz_x, versatz_y)
    verschoben = versatz != (0.0, 0.0)
    klemm = klemmdicke(platte)
    if klemm < 1.0:
        raise ParameterFehler(tr("Skadis-Platte {p} mm zu dick für den Verbinder (Steg {s} mm).").format(
            p=_z(f"{platte:g}"), s=_z(f"{STEG_L:g}")))
    if boden < klemm:
        raise ParameterFehler(tr("Rückwand muss mindestens {k} mm dick sein (Klemmdicke des Verbinders).").format(
            k=_z(f"{klemm:.2f}")))
    t_min = max(boden + MIN_FREI, klemm + ABD_H + 0.5 + D_ZUNGE)
    if T < t_min:
        raise ParameterFehler(tr("Tiefe zu klein: mindestens {t} mm (Rückwand/Verbinder + Klickmechanik).").format(
            t=_z(f"{t_min:.1f}")))
    if art in ABZWEIGE:
        return abzweig(art, spalten, hoehe, tiefe, boden, richtung, kabel, lueftung, platte, abgang_v, abgang_h,
                       versatz, angeschnitten)
    if art == "gehaeuse" and umriss:
        return gehaeuse_form(umriss, tiefe, boden, platte, lueftung, versatz, anschluesse, platine)

    waende = waende_von(art, richtung)

    # ---------------- Unterteil ----------------
    aussen = cq.Workplane("XY").box(B, H, T, centered=False).edges("|Z").fillet(RADIUS)
    x0 = WAND if "links" in waende else -1
    x1 = B - WAND if "rechts" in waende else B + 1
    y0 = WAND if "unten" in waende else -1
    y1 = H - WAND if "oben" in waende else H + 1
    innen = cq.Workplane("XY").box(x1 - x0, y1 - y0, T, centered=False).translate((x0, y0, boden))
    unterteil = aussen.cut(innen)

    # Rastwulste über die ganze Wandlänge
    for w in waende:
        if w in ("links", "rechts"):
            a, e = max(y0, 0), min(y1, H)
        else:
            a, e = max(x0, 0), min(x1, B)
        unterteil = unterteil.union(an_wand(prisma(wulst_profil(T), e - a), w, a, e - a, B, H))

    # Hebelkerbe zum Öffnen (außen an der Oberkante der ersten Wand, mittig)
    w0 = waende[0]
    kb, kt, kh = 10.0, 1.0, 1.5
    if w0 in ("links", "rechts"):
        kerbe = cq.Workplane("XY").box(kt, kb, kh, centered=False).translate(
            (0 if w0 == "links" else B - kt, H / 2 - kb / 2, T - kh))
    else:
        kerbe = cq.Workplane("XY").box(kb, kt, kh, centered=False).translate(
            (B / 2 - kb / 2, 0 if w0 == "unten" else H - kt, T - kh))
    unterteil = unterteil.cut(kerbe)

    # Kabelöffnungen an der Rückwand-Seite der Wände
    for spec in kabel:
        wand, kw, kh2, pos = parse_kabel(spec)
        if wand not in waende:
            raise ParameterFehler(tr("Kabelöffnung '{spec}': Wand '{wand}' gibt es bei diesem Teil nicht ({waende}).")
                                  .format(spec=spec, wand=tr(wand), waende=", ".join(tr(w) for w in waende)))
        if kh2 > T - boden - D_ZUNGE - 1:
            raise ParameterFehler(tr("Kabelöffnung '{spec}': zu hoch, max. {h} mm bei dieser Tiefe.").format(
                spec=spec, h=_z(f"{T - boden - D_ZUNGE - 1:.1f}")))
        if wand in ("links", "rechts"):
            if kw > H - 2 * WAND:
                raise ParameterFehler(tr("Kabelöffnung '{spec}': breiter als die Wand ({b} mm innen).").format(
                    spec=spec, b=_z(f"{H - 2 * WAND:g}")))
            c = H / 2 if pos is None else min(max(pos, kw / 2), H - kw / 2)   # an der Wand halten
            xs = -1 if wand == "links" else B - WAND - 1
            box = cq.Workplane("XY").box(WAND + 2, kw, kh2, centered=False).translate((xs, c - kw / 2, boden))
        else:
            if kw > B - 2 * WAND:
                raise ParameterFehler(tr("Kabelöffnung '{spec}': breiter als die Wand ({b} mm innen).").format(
                    spec=spec, b=_z(f"{B - 2 * WAND:g}")))
            c = B / 2 if pos is None else min(max(pos, kw / 2), B - kw / 2)   # an der Wand halten
            ys = -1 if wand == "unten" else H - WAND - 1
            box = cq.Workplane("XY").box(kw, WAND + 2, kh2, centered=False).translate((c - kw / 2, ys, boden))
        unterteil = unterteil.cut(box)

    taschen = []
    if art == "gehaeuse":
        for a in anschluesse:
            tasche, durchgang = kanal_anschluss(a, B, H, T, boden)
            taschen.append(tasche)
            unterteil = unterteil.cut(tasche)
            if durchgang is not None:
                unterteil = unterteil.cut(durchgang)

    # Langlöcher in der Rückwand
    # Lochmitte so weit von der Außenkante, dass der runde Freiraum für die Abdeckung ganz innerhalb
    # der Wände liegt (keine Ausfräsung in der Wand). In X ist das Teil dafür verbreitert (zugabe_x).
    hb, hl = (LOCH_B + LOCH_SPIEL) / 2, (LOCH_L + LOCH_SPIEL) / 2
    mx = my = WAND + FREI_R            # Mindestabstand Lochmitte - Außenkante
    rand_offen = 3.0                   # Abstand Langloch-Ende zum offenen Kanalende
    pts = _pts_gerade(art, spalten, B, H, x_off, waende, versatz, richtung)
    if not pts and verschoben:
        raise ParameterFehler(tr("In dieser Lage auf der Platte ist kein Verbinder möglich – Verschiebung ändern "
                                 "oder Höhe bzw. Spalten vergrößern."))
    if not pts:
        if "unten" in waende:
            h_min = 2 * my
        else:
            h_min = 2 * hl + 2 * rand_offen
        raise ParameterFehler(tr("Kein Platz für einen Verbinder – Höhe mindestens {h} mm (Langloch + Drehraum für "
                                "den Verbinder-Flansch).").format(h=_z(f"{h_min:.1f}")))
    zusatz = []
    if angeschnitten:
        # an Wänden gelten die normalen Grenzen, an offenen Enden reicht es, wenn das Langloch das Teil
        # (mind. 1 mm) anschneidet
        def passt_offen(px, py):
            eps = 1e-6
            ok_x = ((px >= mx - eps) if "links" in waende else px + hb > 1.0) and \
                   ((px <= B - mx + eps) if "rechts" in waende else px - hb < B - 1.0)
            ok_y = ((py >= my - eps) if "unten" in waende else py + hl > 1.0) and \
                   ((py <= H - my + eps) if "oben" in waende else py - hl < H - 1.0)
            return ok_x and ok_y
        zusatz = angeschnittene_loecher(pts, (0.0, 0.0, B, H), passt_offen)
    platine = platine_normal(platine) if art == "gehaeuse" else None
    if platine:
        # Verbinder, die einem Abstandsbolzen im Weg sind, entfallen (kein Langloch, keine Mulde)
        pts = platine_pruefen(platine, B, H, T, boden, klemm, pts)
        zusatz = [p for p in zusatz if p not in platine_entfallen(platine, B, H, zusatz)]
    unterteil = loecher_schneiden(unterteil, pts + zusatz, boden, klemm)
    if platine:
        bolzen, bohrung = platine_bolzen(platine, B, H, boden)
        unterteil = unterteil.union(bolzen).cut(bohrung)

    # ---------------- Deckel ----------------
    deckel = (
        cq.Workplane("XY").box(B, H, DECKEL, centered=False).translate((0, 0, T))
        .edges("|Z").fillet(RADIUS)
        .faces(">Z").edges().chamfer(DECKEL_FASE)
    )
    eck = ZUNGE_ECK
    for w in waende:
        if w in ("links", "rechts"):
            a = (y0 + eck) if "unten" in waende else 2.0
            e = (y1 - eck) if "oben" in waende else H - 2.0
        else:
            a = (x0 + eck) if "links" in waende else 2.0
            e = (x1 - eck) if "rechts" in waende else B - 2.0
        for s, l in segmente(a, e):
            deckel = deckel.union(an_wand(prisma(zungen_profil(T), l), w, s, l, B, H))

    if lueftung:
        innen_b = (x1 - x0) if art == "gehaeuse" else B
        innen_h = (y1 - y0) if art == "gehaeuse" else H
        deckel = lueftungsschlitze(deckel, B / 2, H / 2, innen_b, innen_h, T)
    for tasche in taschen:                       # Kanal mit Deckel höher als die Gehäusewand: Deckel mit ausschneiden
        deckel = deckel.cut(tasche)

    return unterteil, deckel, pts, (B, H, T)


ANSCHLUSS_SPIEL = 0.3    # Luft rund um ein Kanalende in der Gehäusetasche


def kanal_anschluss(a, B, H, T, boden):
    """Ausschnitte für ein Kanalende an einer Gehäusewand.
    a = (wand, a_aussen, b_aussen, a_innen, b_innen, einschub, tiefe_kanal, boden_kanal[, c]): Spannen entlang der
    Wand (mm im Gehäuse), einschub = so weit ragt das Kanalende über die Außenkante in die Wand; c = Lage der
    Außenfläche der Wand (Gehäuse mit freiem Umriss; sonst 0 bzw. B/H).
    Ergebnis: (Tasche für das Kanalende mit Deckel, Durchgang für die Kabel oder None)."""
    wand, aa, ba, ai, bi, ein, tk, bk = a[:8]
    c = float(a[8]) if len(a) > 8 else {"links": 0.0, "rechts": B, "unten": 0.0, "oben": H}[wand]   # Außenfläche
    s = ANSCHLUSS_SPIEL
    t_tasche = max(float(ein), 0.0) + s                  # ab Außenkante nach innen
    z_oben = float(tk) + DECKEL + s
    z0, z1 = max(boden, float(bk)), min(float(tk), T - D_ZUNGE - 1.0)   # unter den Deckelzungen bleiben
    innen = WAND + WULST + 1.0                           # durch Wand und Rastwulst

    def kasten(n0, n1, l0, l1, za, ze):
        """Quader: n = quer zur Wand (ab Außenkante nach innen), l = entlang der Wand."""
        if wand == "links":
            x0, x1, y0, y1 = c + n0, c + n1, l0, l1
        elif wand == "rechts":
            x0, x1, y0, y1 = c - n1, c - n0, l0, l1
        elif wand == "unten":
            x0, x1, y0, y1 = l0, l1, c + n0, c + n1
        else:
            x0, x1, y0, y1 = l0, l1, c - n1, c - n0
        return cq.Workplane("XY").box(x1 - x0, y1 - y0, ze - za, centered=False).translate((x0, y0, za))

    tasche = kasten(-1.0, t_tasche, aa - s, ba + s, -1.0, z_oben)
    durchgang = kasten(-1.0, innen, ai, bi, z0, z1) if z1 - z0 >= 2.0 and bi - ai >= 2.0 else None
    return tasche, durchgang


# --------------------------------------------------------------------------------------
# Gehäuse mit frei gezeichnetem Umriss (waagerecht, senkrecht, 45°)
# --------------------------------------------------------------------------------------
# umriss: Eckpunkte (mm) der gezeichneten Kontur – Rasterlinien, linke untere Ecke des umschließenden Rechtecks
# = (0, 0). Im Teil liegt die Kontur um TEIL_SPALT/2 tiefer (Teil-Koordinaten = umriss - TEIL_SPALT/2), die
# Außenwand ist die um TEIL_SPALT/2 nach innen versetzte Kontur – wie bei den anderen Teilen: lückenlos
# aneinandersetzbar, Langlöcher im 20-mm-Raster der Kontur.
def _poly_flaeche(poly):
    return sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(poly, poly[1:] + poly[:1])) / 2


def _schwerpunkt(poly):
    """Flächenschwerpunkt eines Polygons."""
    a = _poly_flaeche(poly)
    if abs(a) < 1e-9:
        return (sum(p[0] for p in poly) / len(poly), sum(p[1] for p in poly) / len(poly))
    sx = sy = 0.0
    for (x0, y0), (x1, y1) in zip(poly, poly[1:] + poly[:1]):
        k = x0 * y1 - x1 * y0
        sx += (x0 + x1) * k
        sy += (y0 + y1) * k
    return (sx / (6 * a), sy / (6 * a))


def umriss_normal(umriss):
    """Eckpunkte als float, gegen den Uhrzeigersinn, ohne doppelte und gerade durchlaufende Punkte."""
    pts = [(float(x), float(y)) for x, y in umriss]
    if pts and pts[0] == pts[-1]:
        pts.pop()
    out = []
    for p in pts:
        if not out or (abs(p[0] - out[-1][0]) > 1e-9 or abs(p[1] - out[-1][1]) > 1e-9):
            out.append(p)
    geaendert = True
    while geaendert and len(out) >= 3:
        geaendert = False
        for i in range(len(out)):
            a, b, c = out[i - 1], out[i], out[(i + 1) % len(out)]
            if abs((b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])) < 1e-9:
                out.pop(i)
                geaendert = True
                break
    if len(out) < 3 or abs(_poly_flaeche(out)) < 1.0:
        raise ParameterFehler(tr("Gehäuse-Umriss braucht mindestens drei Ecken und eine Fläche."))
    return out if _poly_flaeche(out) > 0 else out[::-1]


def _einwaerts(poly, d):
    """Polygon (gegen den Uhrzeigersinn) um d nach innen versetzen (scharfe Ecken). None, wenn es dabei
    umklappt (zu schmal)."""
    n = len(poly)
    linien = []
    for i in range(n):
        (x0, y0), (x1, y1) = poly[i], poly[(i + 1) % n]
        lg = math.hypot(x1 - x0, y1 - y0)
        ax, ay = (x1 - x0) / lg, (y1 - y0) / lg
        linien.append(((x0 - ay * d, y0 + ax * d), (ax, ay)))       # innen = links der Laufrichtung
    neu = []
    for i in range(n):
        (p, a), (q, b) = linien[i - 1], linien[i]
        det = a[0] * b[1] - a[1] * b[0]
        t = ((q[0] - p[0]) * b[1] - (q[1] - p[1]) * b[0]) / det
        neu.append((p[0] + a[0] * t, p[1] + a[1] * t))
    for i in range(n):                                               # Kanten dürfen nicht umdrehen
        (x0, y0), (x1, y1) = poly[i], poly[(i + 1) % n]
        (u0, v0), (u1, v1) = neu[i], neu[(i + 1) % n]
        if (x1 - x0) * (u1 - u0) + (y1 - y0) * (v1 - v0) <= 1e-6:
            return None
    return neu if _poly_flaeche(neu) > 1.0 else None


def _im_poly(poly, x, y):
    drin = False
    for (x0, y0), (x1, y1) in zip(poly, poly[1:] + poly[:1]):
        if (y0 > y) != (y1 > y) and x < x0 + (y - y0) * (x1 - x0) / (y1 - y0):
            drin = not drin
    return drin


def _abstand_kante(poly, x, y):
    best = float("inf")
    for (x0, y0), (x1, y1) in zip(poly, poly[1:] + poly[:1]):
        dx, dy = x1 - x0, y1 - y0
        t = max(0.0, min(1.0, ((x - x0) * dx + (y - y0) * dy) / (dx * dx + dy * dy)))
        best = min(best, math.hypot(x - x0 - t * dx, y - y0 - t * dy))
    return best


def form_konturen(umriss):
    """(Kontur, Außenwand, Innenwand) in Teil-Koordinaten, gegen den Uhrzeigersinn."""
    kontur = [(x - TEIL_SPALT / 2, y - TEIL_SPALT / 2) for x, y in umriss_normal(umriss)]
    aussen = _einwaerts(kontur, TEIL_SPALT / 2)
    innen = _einwaerts(kontur, TEIL_SPALT / 2 + WAND) if aussen else None
    if not aussen or not innen:
        raise ParameterFehler(tr("Gehäuse-Umriss ist an einer Stelle zu schmal."))
    return kontur, aussen, innen


def form_masse(umriss):
    """Außenmaße (B, H) – umschließendes Rechteck der Außenwand ab (0, 0)."""
    _, aussen, _ = form_konturen(umriss)
    return max(p[0] for p in aussen), max(p[1] for p in aussen)


def form_loecher(umriss, versatz=(0.0, 0.0)):
    """Langloch-Mitten im Gehäuse mit freiem Umriss – ohne CAD. Raster wie bei allen Teilen (Spalten 20 mm,
    Löcher einer Spalte 40 mm auseinander, Nachbarspalten um 20 mm versetzt), an der Kontur ausgerichtet; der
    Freiraum der Abdeckung liegt ganz innerhalb der Wände. Gewählt wird die Lage mit den meisten Löchern,
    versatz verschiebt sie wie bei loch_versatz()."""
    kontur, aussen, _ = form_konturen(umriss)
    rand = WAND + FREI_R
    x_max = max(p[0] for p in aussen) + RASTER
    y_max = max(p[1] for p in aussen) + 2 * RASTER

    def gitter(par, fx, fy):
        pts = []
        for j in range(-2, int(x_max // RASTER) + 2):
            for m in range(-3, int(y_max // RASTER) + 2):
                if (j + m) % 2 != par:
                    continue
                x = RASTER / 2 + j * RASTER - TEIL_SPALT / 2 + fx
                y = RASTER / 2 + m * RASTER - TEIL_SPALT / 2 + fy
                if _im_poly(aussen, x, y) and _abstand_kante(aussen, x, y) >= rand - 1e-6:
                    pts.append((round(x, 6), round(y, 6)))
        return pts

    beste = max(((len(gitter(par, fx, fy)), -par, -fx, -fy) for par in (0, 1) for fx in (0.0, 10.0)
                 for fy in (0.0, 10.0)))
    par, fx, fy = -beste[1], -beste[2], -beste[3]
    hx, hy = versatz
    return gitter(par, fx + hx, fy + hy)


def _an_kante(solid, s, a):
    """Mit prisma() erzeugtes Teil (Wand-Innenfläche bei x = 0, Raum bei +x, Länge entlang +y) an eine Kante
    setzen: Anfang s, Laufrichtung a (Einheitsvektor), Innenraum rechts der Laufrichtung."""
    w = math.degrees(math.atan2(a[1], a[0])) - 90.0
    return solid.rotate((0, 0, 0), (0, 0, 1), w).translate((s[0], s[1], 0))


def _kanten_innen(innen):
    """Wand-Innenflächen als (Anfang, Richtung, Länge, Innenwinkel am Anfang, am Ende) – im Uhrzeigersinn
    durchlaufen, damit der Innenraum rechts liegt."""
    cw = innen[::-1]
    n = len(cw)
    kanten = []
    for i in range(n):
        p, q = cw[i], cw[(i + 1) % n]
        lg = math.hypot(q[0] - p[0], q[1] - p[1])
        kanten.append((p, ((q[0] - p[0]) / lg, (q[1] - p[1]) / lg), lg))

    def winkel(a1, a2):                 # Innenwinkel zwischen ankommender und abgehender Kante (Grad)
        d = math.degrees(math.atan2(a1[0] * a2[1] - a1[1] * a2[0], a1[0] * a2[0] + a1[1] * a2[1]))
        return 180.0 + d                # Rechtskurve (konvexe Ecke) < 180
    out = []
    for i, (p, a, lg) in enumerate(kanten):
        out.append((p, a, lg, winkel(kanten[i - 1][1], a), winkel(a, kanten[(i + 1) % n][1])))
    return out


def _eck_abstand(phi):
    """Abstand der Deckelzungen von einer Ecke mit Innenwinkel phi (Grad)."""
    if phi >= 179.0:
        return ZUNGE_RAND + WULST
    return max(ZUNGE_RAND, ZUNGE_ECK / math.tan(math.radians(phi) / 2))


def _poly_koerper(poly, z0, h):
    return cq.Workplane("XY").workplane(offset=z0).polyline(poly).close().extrude(h)


def gehaeuse_form(umriss, tiefe, boden, platte=PLATTE, lueftung=False, versatz=(0.0, 0.0), anschluesse=(),
                  platine=None):
    """Gehäuse mit frei gezeichnetem Umriss: (Unterteil, Deckel, Langlöcher, (B, H, T)).
    platine: wie bei bauteil(); mit platine["auto"] sucht sich die Platine selbst eine freie Lage."""
    T = tiefe
    klemm = klemmdicke(platte)
    _, aussen, innen = form_konturen(umriss)
    B, H = max(p[0] for p in aussen), max(p[1] for p in aussen)

    unterteil = _ecken_runden(_poly_koerper(aussen, 0, T), RADIUS)
    unterteil = unterteil.cut(_poly_koerper(innen, boden, T + 1))
    kanten = _kanten_innen(innen)
    for p, a, lg, _, _ in kanten:                        # Rastwulste über die ganze Wandlänge
        unterteil = unterteil.union(_an_kante(prisma(wulst_profil(T), lg), p, a))

    # Hebelkerbe zum Öffnen: außen an der längsten Wand, mittig
    p, a, lg, _, _ = max(kanten, key=lambda k: k[2])
    kerbe = cq.Workplane("XY").box(2.0, 10.0, 1.5, centered=False).translate((-WAND - 1.0, lg / 2 - 5.0, T - 1.5))
    unterteil = unterteil.cut(_an_kante(kerbe, p, a))

    taschen = []
    for an in anschluesse:
        tasche, durchgang = kanal_anschluss(an, B, H, T, boden)
        taschen.append(tasche)
        unterteil = unterteil.cut(tasche)
        if durchgang is not None:
            unterteil = unterteil.cut(durchgang)

    pts = form_loecher(umriss, versatz)
    if not pts:
        raise ParameterFehler(tr("Kein Platz für einen Verbinder – Gehäuse-Umriss größer zeichnen."))
    pl = platine_normal(platine)
    if pl:                                    # Verbinder, die einem Abstandsbolzen im Weg sind, entfallen
        pts = platine_pruefen(pl, B, H, T, boden, klemm, pts, poly=innen)
    unterteil = loecher_schneiden(unterteil, pts, boden, klemm)
    if pl:
        bolzen, bohrung = platine_bolzen(pl, B, H, boden)
        unterteil = unterteil.union(bolzen).cut(bohrung)

    # Deckel in derselben Form, Rastzungen an jeder Wand (Abstand zu den Ecken je nach Winkel)
    deckel = _ecken_runden(_poly_koerper(aussen, T, DECKEL), RADIUS)
    try:
        deckel = deckel.faces(">Z").edges().chamfer(DECKEL_FASE)
    except Exception:  # noqa: BLE001 – sehr kurze Kanten: ohne Fase
        pass
    for p, a, lg, w0, w1 in kanten:
        e0, e1 = _eck_abstand(w0), _eck_abstand(w1)
        for s0, l in segmente(e0, lg - e1):
            start = (p[0] + a[0] * s0, p[1] + a[1] * s0)
            deckel = deckel.union(_an_kante(prisma(zungen_profil(T), l), start, a))

    if lueftung:                                           # Schlitze, soweit sie ganz innen liegen
        frei = _einwaerts(innen, WULST + SPIEL + ZUNGE + ZUNGE_FASE + 2.0)
        if frei:
            xs = [p[0] for p in frei]
            ys = [p[1] for p in frei]
            cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
            sl, sb, sa = max(10.0, min((max(ys) - min(ys)) * 0.5, 40.0)), 2.0, 5.0
            n = int(((max(xs) - min(xs)) * 0.6) // sa)
            mitten = [(cx + (i - (n - 1) / 2) * sa, cy) for i in range(max(0, n))]
            mitten = [(x, y) for x, y in mitten
                      if all(_im_poly(frei, x + dx, y + dy) for dx in (-sb / 2, sb / 2) for dy in (-sl / 2, sl / 2))]
            if mitten:
                deckel = deckel.cut(cq.Workplane("XY").workplane(offset=T - 1).pushPoints(mitten)
                                    .slot2D(sl, sb, angle=90).extrude(DECKEL + 2))
    for tasche in taschen:
        deckel = deckel.cut(tasche)
    return unterteil, deckel, pts, (B, H, T)


def form_rechtecke(umriss, schritt=2.0):
    """Grundriss der Außenwand als Rechtecke (für Überlappungsprüfungen ohne CAD). Waagerechte Streifen von
    höchstens schritt mm Höhe; an Schrägen reicht jeder Streifen bis zur weitesten Stelle (nach außen gerundet)."""
    _, aussen, _ = form_konturen(umriss)
    kanten = list(zip(aussen, aussen[1:] + aussen[:1]))
    ys = sorted({round(p[1], 6) for p in aussen})

    def schnitte(y):
        return sorted(ax + (bx - ax) * (y - ay) / (by - ay) for (ax, ay), (bx, by) in kanten if (ay > y) != (by > y))
    out = []
    for ya, yb in zip(ys, ys[1:]):
        schraeg = any(ax != bx and min(ay, by) < yb - 1e-9 and max(ay, by) > ya + 1e-9 for (ax, ay), (bx, by) in kanten)
        n = max(1, math.ceil((yb - ya) / schritt)) if schraeg else 1
        for k in range(n):
            y0, y1 = ya + (yb - ya) * k / n, ya + (yb - ya) * (k + 1) / n
            unten, oben = schnitte(y0 + 1e-7), schnitte(y1 - 1e-7)      # im Streifen keine Ecken -> gleich viele
            for m in range(0, min(len(unten), len(oben)) - 1, 2):
                out.append((min(unten[m], oben[m]), y0, max(unten[m + 1], oben[m + 1]), y1))
    return out


# --------------------------------------------------------------------------------------
# Platine im Gehäuse: Abstandsbolzen auf der Rückwand
# --------------------------------------------------------------------------------------
# Vorlagen: Name, Platinenbreite, -höhe, Löcher (x, y ab Ecke links unten), passende Befestigung
PLATINEN = {
    "rpi": ("Raspberry Pi 3 / 4 / 5", 85.0, 56.0, [(3.5, 3.5), (61.5, 3.5), (3.5, 52.5), (61.5, 52.5)],
            "m25_einsatz"),
    "rpi_zero": ("Raspberry Pi Zero", 65.0, 30.0, [(3.5, 3.5), (61.5, 3.5), (3.5, 26.5), (61.5, 26.5)],
                 "m25_einsatz"),
    "uno": ("Arduino Uno", 68.58, 53.34, [(13.97, 2.54), (15.24, 50.8), (66.04, 7.62), (66.04, 35.56)],
            "m3_einsatz"),
    "mega": ("Arduino Mega 2560", 101.6, 53.34, [(13.97, 2.54), (15.24, 50.8), (66.04, 7.62), (66.04, 35.56),
                                                  (90.17, 50.8), (96.52, 2.54)], "m3_einsatz"),
    "eigen": ("Eigene (Rechteck)", None, None, None, "m3_einsatz"),
}
# Lochrasterplatinen (doppelseitige Standardgrößen): Befestigungslöcher Ø 2 mm, Mitte 2 mm vom Rand
LOCHRASTER = [(80, 20), (70, 30), (60, 40), (70, 50), (80, 60), (90, 70), (120, 80), (150, 90)]
# Abweichungen: Lochabstand (Mitte zu Mitte) in Breite und Höhe, passende Befestigung
# 90 × 70: Löcher Ø 3,2 mm, Lochabstand 85 × 65 mm -> M3
# 70 × 50: Löcher Ø 2 mm, Lochabstand 68 × 46 mm; 70 × 30: Ø 2 mm, 65 × 25 mm; 60 × 40: 55 × 35 mm
LOCHRASTER_ABWEICHUNG = {(90, 70): (85.0, 65.0, "m3_einsatz"),
                         (70, 50): (68.0, 46.0, "m2_einsatz"),
                         (70, 30): (65.0, 25.0, "m2_einsatz"),
                         (60, 40): (55.0, 35.0, "m2_einsatz")}
_eigen = PLATINEN.pop("eigen")
for _b, _h in LOCHRASTER:
    _lb, _lh, _bef = LOCHRASTER_ABWEICHUNG.get((_b, _h), (_b - 4.0, _h - 4.0, "m2_einsatz"))
    _rx, _ry = (_b - _lb) / 2, (_h - _lh) / 2
    PLATINEN[f"lr{_b}x{_h}"] = (f"Lochraster {_b} × {_h} mm", float(_b), float(_h),
                                [(_rx, _ry), (_b - _rx, _ry), (_rx, _h - _ry), (_b - _rx, _h - _ry)], _bef)
PLATINEN["eigen"] = _eigen
# Befestigung: Name, Bohrung im Bolzen, Bohrtiefe, Bolzendurchmesser
BEFESTIGUNGEN = {
    "m3_einsatz": ("M3 Gewindeeinsatz (einschmelzen)", 4.0, 5.7, 7.0),
    "m25_einsatz": ("M2,5 Gewindeeinsatz (einschmelzen)", 3.6, 5.7, 6.4),
    "m2_einsatz": ("M2 Gewindeeinsatz (einschmelzen)", 3.2, 4.0, 5.6),
    "m3_schraube": ("M3 Schraube, selbstschneidend", 2.5, 8.0, 6.0),
    "m25_schraube": ("M2,5 Schraube, selbstschneidend", 2.1, 8.0, 5.5),
    "m2_schraube": ("M2 Schraube, selbstschneidend", 1.6, 6.0, 5.0),
    # durchgehende Bohrung, Mutter von der Rückseite in eine Sechskanttasche (Bohrtiefe hier ohne Bedeutung)
    "m2_mutter": ("M2 Schraube + Sechskantmutter (Rückseite)", 2.4, 0.0, 5.6),
}
# Sechskantmuttern in der Rückseite: Schlüsselweite und Höhe der Tasche (mit Spiel). M2 nach DIN 934: SW 4, m 1,6
MUTTERN = {"m2_mutter": (4.0 + 0.3, 1.6 + 0.3)}
MUTTER_DECKE = 1.2       # so viel Rückwand bleibt über der Muttertasche stehen
PLATINE_DICKE = 1.6      # Leiterplatte
BOLZEN_FUSS = 1.2        # 45°-Verstärkung am Bolzenfuß (radial und hoch)
BOLZEN_RESTBODEN = 0.6   # so viel Rückwand bleibt unter der Bohrung stehen
PLATINE_STANDARD = dict(vorlage="rpi", b=60.0, h=40.0, lx=50.0, ly=30.0, dx=0.0, dy=0.0, drehung=0,
                        bolzen=5.0, befestigung="m25_einsatz", bauteile=15.0)


def platine_geometrie(pl):
    """(Breite, Höhe, Löcher relativ zur Platinenmitte) nach der Drehung (gegen den Uhrzeigersinn)."""
    v = PLATINEN.get(pl.get("vorlage"), PLATINEN["eigen"])
    if v[1] is None:
        b, h, lx, ly = (float(pl[k]) for k in ("b", "h", "lx", "ly"))
        if lx <= 0 or ly <= 0 or lx > b or ly > h:
            raise ParameterFehler(tr("Platine: Lochabstand muss kleiner als die Platine sein."))
        loecher = [((b - lx) / 2 + i * lx, (h - ly) / 2 + j * ly) for i in (0, 1) for j in (0, 1)]
    else:
        b, h, loecher = v[1], v[2], v[3]
    rel = [(x - b / 2, y - h / 2) for x, y in loecher]
    d = int(pl.get("drehung", 0)) % 360
    for _ in range(d // 90):
        b, h = h, b
        rel = [(-y, x) for x, y in rel]
    return b, h, rel


MIN_VERBINDER = 2       # so viele Verbinder müssen neben den Abstandsbolzen mindestens bleiben


def _entfallen(pts, cx, cy, rel, d_bolzen):
    """Verbinder, deren Mulde einem Abstandsbolzen im Weg ist."""
    grenze = FREI_R + d_bolzen / 2 + BOLZEN_FUSS + 0.3
    return [p for p in pts if any(math.hypot(cx + x - p[0], cy + y - p[1]) < grenze for x, y in rel)]


def platine_entfallen(pl, B, H, pts):
    """Verbinder (Langlöcher), die wegen der Abstandsbolzen entfallen."""
    pl = platine_normal(pl)
    _, _, rel = platine_geometrie(pl)
    return _entfallen(pts, B / 2 + pl["dx"], H / 2 + pl["dy"], rel, BEFESTIGUNGEN[pl["befestigung"]][3])


_einwaerts_merk = {}


def _einwaerts_gemerkt(poly, d):
    k = (tuple(poly), round(d, 6))
    if k not in _einwaerts_merk:
        if len(_einwaerts_merk) > 64:
            _einwaerts_merk.clear()
        _einwaerts_merk[k] = _einwaerts(list(poly), d)
    return _einwaerts_merk[k]


def _rechteck_im_poly(poly, r):
    """Liegt das Rechteck (x0, y0, x1, y1) ganz im Polygon? (Berühren erlaubt)"""
    e = 1e-6
    x0, y0, x1, y1 = r[0] + e, r[1] + e, r[2] - e, r[3] - e
    if not all(_im_poly(poly, x, y) for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))):
        return False
    for (ax, ay), (bx, by) in zip(poly, poly[1:] + poly[:1]):     # keine Kante darf das Rechteck schneiden
        t0, t1, dx, dy = 0.0, 1.0, bx - ax, by - ay
        for p, q in ((-dx, ax - x0), (dx, x1 - ax), (-dy, ay - y0), (dy, y1 - ay)):
            if abs(p) < 1e-12:
                if q < 0:
                    t0, t1 = 1.0, 0.0
                    break
            else:
                t = q / p
                if p < 0:
                    t0 = max(t0, t)
                else:
                    t1 = min(t1, t)
        if t1 - t0 > 1e-9:
            return False
    return True


def _platine_lage_ok(pl, B, H, T, boden, klemm, pts, dx, dy, befestigung, geo, poly=None):
    """Probleme, die von der Lage der Platine abhängen (leer = passt). pts: verbleibende Verbinder.
    poly: Innenwand eines Gehäuses mit freiem Umriss (sonst Rechteck B × H mit Wandstärke WAND)."""
    b, h, rel = geo
    _, _, _, d_bolzen = befestigung
    cx, cy = B / 2 + dx, H / 2 + dy
    oben = boden + pl["bolzen"] + PLATINE_DICKE + pl["bauteile"]
    # oberhalb der Rastzungen/-wulste braucht die Platine mehr Abstand zur Wand
    rand = 0.5 if oben < T - D_ZUNGE - 3.0 else WULST + SPIEL + ZUNGE + ZUNGE_FASE + 0.5
    probleme = []
    r_fuss = d_bolzen / 2 + BOLZEN_FUSS
    rechteck = (cx - b / 2, cy - h / 2, cx + b / 2, cy + h / 2)
    if poly is not None:
        frei = _einwaerts_gemerkt(poly, rand)
        if frei is None or not _rechteck_im_poly(frei, rechteck) or \
                any(not _im_poly(poly, cx + x, cy + y) or _abstand_kante(poly, cx + x, cy + y) < r_fuss - 1e-6
                    for x, y in rel):
            probleme.append("rand")
    else:
        x0, y0, x1, y1 = WAND + rand, WAND + rand, B - WAND - rand, H - WAND - rand
        if rechteck[0] < x0 - 1e-6 or rechteck[1] < y0 - 1e-6 or rechteck[2] > x1 + 1e-6 or \
                rechteck[3] > y1 + 1e-6 or \
                any(cx + x - r_fuss < WAND - 1e-6 or cx + x + r_fuss > B - WAND + 1e-6 or
                    cy + y - r_fuss < WAND - 1e-6 or cy + y + r_fuss > H - WAND + 1e-6 for x, y in rel):
            probleme.append("rand")
    if boden + pl["bolzen"] < klemm + ABD_H + 0.5:          # Platine läge auf einer Verriegelung
        r = ABD_D / 2 + 0.5
        for px, py in pts:
            nx = min(max(px, rechteck[0]), rechteck[2])
            ny = min(max(py, rechteck[1]), rechteck[3])
            if math.hypot(px - nx, py - ny) < r:
                probleme.append("verriegelung")
                break
    return probleme


def platine_mitte(B, H, poly=None):
    """Ziel-Lage (dx, dy) der Platinenmitte: Gehäusemitte, bei freiem Umriss der Schwerpunkt des Innenraums."""
    if poly is None:
        return (0.0, 0.0)
    gx, gy = _schwerpunkt(poly)
    return (gx - B / 2, gy - H / 2)


def platine_ausweichen(pl, B, H, T, boden, klemm, pts, schritt=1.0, poly=None):
    """Lage (dx, dy) der Platine möglichst mittig im Gehäuse, an der sie passt und genug Verbinder bleiben –
    oder None. poly: Innenwand eines Gehäuses mit freiem Umriss (Mitte = Schwerpunkt des Innenraums)."""
    geo = platine_geometrie(pl)
    bef = BEFESTIGUNGEN[pl["befestigung"]]
    zx, zy = platine_mitte(B, H, poly)
    mx, my = (B - 2 * WAND) / 2, (H - 2 * WAND) / 2
    kand = [(0.0, round(zx, 1), round(zy, 1))]                 # genau die Mitte zuerst
    nx, ny = int(mx // schritt), int(my // schritt)
    for i in range(-nx, nx + 1):
        for j in range(-ny, ny + 1):
            dx, dy = i * schritt, j * schritt
            kand.append(((dx - zx) ** 2 + (dy - zy) ** 2, dx, dy))
    kand.sort()
    for _, dx, dy in kand:
        weg = _entfallen(pts, B / 2 + dx, H / 2 + dy, geo[2], bef[3])
        rest = [p for p in pts if p not in weg]
        if len(rest) < min(MIN_VERBINDER, len(pts)):
            continue
        if not _platine_lage_ok(pl, B, H, T, boden, klemm, rest, dx, dy, bef, geo, poly):
            return (dx, dy)
    return None


def platine_pruefen(pl, B, H, T, boden, klemm, pts, poly=None):
    """Wirft ParameterFehler mit Erklärung und – wenn möglich – einem Vorschlag für eine freie Lage.
    Gibt die verbleibenden Verbinder zurück (die den Bolzen im Weg sind, entfallen).
    poly: Innenwand eines Gehäuses mit freiem Umriss. pl["auto"]: Lage selbst suchen (ab dx/dy) – das Ergebnis
    steht danach in pl["dx"], pl["dy"]."""
    if pl["befestigung"] not in BEFESTIGUNGEN:
        raise ParameterFehler(tr("Unbekannte Befestigung '{b}'.").format(b=pl["befestigung"]))
    bef = BEFESTIGUNGEN[pl["befestigung"]]
    geo = platine_geometrie(pl)
    if pl.get("auto"):
        frei = platine_ausweichen(pl, B, H, T, boden, klemm, pts, 1.0 if poly is None else 2.0, poly)
        if frei is not None:
            pl["dx"], pl["dy"] = frei
    meldungen = []
    if pl["bolzen"] + boden - BOLZEN_RESTBODEN < bef[2] - 1e-6:
        meldungen.append(tr("Abstandsbolzen zu niedrig für die Befestigung: mindestens {h} mm.").format(
            h=_z(f"{bef[2] + BOLZEN_RESTBODEN - boden:.1f}")))
    oben = boden + pl["bolzen"] + PLATINE_DICKE + pl["bauteile"]
    if oben > T - 0.5:
        meldungen.append(tr("Platine mit Bauteilen zu hoch: {o} mm über der Rückseite, unter dem Deckel ist nur bis "
                            "{t} mm Platz – Tiefe erhöhen oder Bolzen kürzer.").format(
            o=_z(f"{oben:.1f}"), t=_z(f"{T - 0.5:.1f}")))
    weg = _entfallen(pts, B / 2 + pl["dx"], H / 2 + pl["dy"], geo[2], bef[3])
    rest = [p for p in pts if p not in weg]
    lage = _platine_lage_ok(pl, B, H, T, boden, klemm, rest, pl["dx"], pl["dy"], bef, geo, poly)
    if len(rest) < min(MIN_VERBINDER, len(pts)):
        lage.append("verbinder")
    texte = {"rand": tr("Platine passt an dieser Stelle nicht ins Gehäuse (Wände, Rastzungen des Deckels)."),
             "verbinder": tr("Die Abstandsbolzen lassen weniger als {n} Verbinder übrig.").format(n=MIN_VERBINDER),
             "verriegelung": tr("Platine läge auf der Verriegelung eines Verbinders – Bolzen mindestens {h} mm hoch.")
             .format(h=_z(f"{klemm + ABD_H + 0.5 - boden:.1f}"))}
    meldungen += [texte[p] for p in lage]
    if lage:
        frei = None if pl.get("auto") else platine_ausweichen(pl, B, H, T, boden, klemm, pts, poly=poly)
        if frei is not None:
            meldungen.append(tr("Freie Lage z. B. bei X = {x} mm, Y = {y} mm (Knopf „Freie Lage suchen“).").format(
                x=_z(f"{frei[0]:g}"), y=_z(f"{frei[1]:g}")))
        else:
            meldungen.append(tr("Keine freie Lage gefunden – Gehäuse größer machen, Platine drehen oder Bolzen "
                                "höher."))
    if meldungen:
        raise ParameterFehler(tr("Platine: ") + " ".join(meldungen))
    return rest


def rueckwand_min(pl):
    """Mindeststärke der Rückwand für die Platinenbefestigung (Muttertasche + Decke) – 0, wenn ohne Belang."""
    pl = platine_normal(pl)
    if not pl or pl["befestigung"] not in MUTTERN:
        return 0.0
    return round(MUTTERN[pl["befestigung"]][1] + MUTTER_DECKE, 2)


def platine_bolzen(pl, B, H, boden):
    """Abstandsbolzen (mit Fuß-Fase und Bohrung) als Körper zum Vereinigen mit dem Unterteil.
    Bei Befestigung mit Mutter: Bohrung durch Bolzen und Rückwand, Sechskanttasche von der Rückseite."""
    _, loch, tiefe, d = BEFESTIGUNGEN[pl["befestigung"]]
    _, _, rel = platine_geometrie(pl)
    cx, cy = B / 2 + pl["dx"], H / 2 + pl["dy"]
    hb = pl["bolzen"]
    koerper = None
    for x, y in rel:
        p = cq.Vector(cx + x, cy + y, boden - 0.01)
        k = cq.Workplane("XY").add(cq.Solid.makeCylinder(d / 2, hb + 0.01, p))
        k = k.union(cq.Workplane("XY").add(cq.Solid.makeCone(d / 2 + BOLZEN_FUSS, d / 2, BOLZEN_FUSS, p)))
        koerper = k if koerper is None else koerper.union(k)
    punkte = [(cx + x, cy + y) for x, y in rel]
    if pl["befestigung"] in MUTTERN:
        sw, mh = MUTTERN[pl["befestigung"]]
        bohrung = (cq.Workplane("XY").workplane(offset=-1.0).pushPoints(punkte).circle(loch / 2)
                   .extrude(boden + hb + 2.0))
        tasche = (cq.Workplane("XY").workplane(offset=-1.0).pushPoints(punkte)
                  .polygon(6, sw / math.cos(math.radians(30))).extrude(mh + 1.0))
        return koerper, bohrung.union(tasche)
    bohr_tiefe = min(tiefe + 0.5, hb + boden - BOLZEN_RESTBODEN)
    bohrung = (cq.Workplane("XY").workplane(offset=boden + hb - bohr_tiefe)
               .pushPoints([(cx + x, cy + y) for x, y in rel]).circle(loch / 2).extrude(bohr_tiefe + 1))
    return koerper, bohrung


def platine_koerper(pl, B, H, boden):
    """Nur zur Anzeige: Leiterplatte mit Löchern und (falls > 0) der Raum für die Bauteile."""
    b, h, rel = platine_geometrie(pl)
    cx, cy = B / 2 + pl["dx"], H / 2 + pl["dy"]
    z = boden + pl["bolzen"]
    lp = (cq.Workplane("XY").box(b, h, PLATINE_DICKE, centered=(True, True, False)).translate((cx, cy, z))
          .faces(">Z").workplane().pushPoints([(cx + x, cy + y) for x, y in rel]).hole(3.2))
    raum = None
    if pl["bauteile"] > 0:
        raum = cq.Workplane("XY").box(b, h, pl["bauteile"], centered=(True, True, False)).translate(
            (cx, cy, z + PLATINE_DICKE))
    return lp, raum


def platine_normal(pl):
    """Vollständige Platinen-Parameter (fehlende Werte aus PLATINE_STANDARD), Zahlen als float."""
    if not pl:
        return None
    p = {**PLATINE_STANDARD, **pl}
    for k in ("b", "h", "lx", "ly", "dx", "dy", "bolzen", "bauteile"):
        p[k] = float(p[k])
    p["drehung"] = int(p["drehung"]) % 360
    return p


def lueftungsschlitze(deckel, cx, cy, innen_b, innen_h, T):
    sb, sl, sa = 2.0, max(10.0, min(innen_h * 0.5, 40.0)), 5.0
    n = int((innen_b * 0.6) // sa)
    if n <= 0:
        return deckel
    xs = [cx + (i - (n - 1) / 2) * sa for i in range(n)]
    schlitze = (
        cq.Workplane("XY").workplane(offset=T - 1)
        .pushPoints([(x, cy) for x in xs])
        .slot2D(sl, sb, angle=90)
        .extrude(DECKEL + 2)
    )
    return deckel.cut(schlitze)


# --------------------------------------------------------------------------------------
# Abzweige: Winkel, T-Stück, Kreuzung – mit einstellbarer Länge der Abgänge
# --------------------------------------------------------------------------------------
# Grundriss in Rasterkoordinaten: die Lochspalten des senkrechten Abgangs liegen bei x = 0..Br
# (Br = Spalten * 20 - 0,4, Langlöcher bei x = 9,8 + 20 j), der waagerechte Abgang bei y = 0..H.
# Außenkontur und Hohlraum sind Vereinigungen achsparalleler Rechtecke; daraus ergibt sich ein
# Zellraster (Zelle = außen / Wand / Innenraum), aus dem Wandflächen, Innenecken und Lochlagen folgen.
AUSSEN, WANDZELLE, HOHL = 0, 1, 2
NORMALE = {"links": (1, 0), "rechts": (-1, 0), "unten": (0, 1), "oben": (0, -1)}   # von der Wand in den Innenraum


def _in(rechtecke, x, y):
    return any(r[0] < x < r[2] and r[1] < y < r[3] for r in rechtecke)


def abgang_paar(wert):
    """Abgangslänge als Paar: senkrecht (unten, oben), waagerecht (links, rechts). Eine Zahl gilt für beide Seiten,
    eine Liste/ein Tupel gibt jeder Seite ihre eigene Länge (Teile aus dem Kanalplan)."""
    if isinstance(wert, (list, tuple)):
        return float(wert[0]), float(wert[1])
    return float(wert), float(wert)


def abgang_wert(a, b):
    """Gegenstück zu abgang_paar: gleiche Längen als eine Zahl, sonst als Liste [a, b]."""
    a, b = round(float(a), 3), round(float(b), 3)
    return a if a == b else [a, b]


def abgang_text(wert):
    a, b = abgang_paar(wert)
    return f"{a:g}" if a == b else f"{a:g}-{b:g}"


def abzweig_layout(art, richtung, spalten, H, lv, lh):
    """lv / lh: Länge der senkrechten / waagerechten Abgänge – Zahl (beide Seiten gleich) oder Paar
    (unten, oben) bzw. (links, rechts)."""
    if art not in ABZWEIGE:
        raise ValueError(art)
    (lu, lo), (ll, lr) = abgang_paar(lv), abgang_paar(lh)
    if min(lu, lo, ll, lr) < 0:
        raise ParameterFehler(tr("Länge der Abgänge darf nicht negativ sein."))
    if H < 2 * WAND + 4:
        raise ParameterFehler(tr("Breite des waagerechten Abgangs (Höhe) zu klein."))
    offen = offene_seiten(art, richtung)
    z = zugabe_x()
    e = ueberstand()       # waagerechter Abgang ragt oben/unten so weit über das Raster (wie ein waagerechter Kanal)
    br = spalten * RASTER - TEIL_SPALT
    xa = -ll if "links" in offen else -z
    xb = br + lr if "rechts" in offen else br + z
    aussen = [(xa, -e, xb, H + e)]
    if "unten" in offen and lu > 0:
        aussen.append((-z, -lu, br + z, 0.0))
    if "oben" in offen and lo > 0:
        aussen.append((-z, H, br + z, H + lo))
    hohl = [
        (xa - 1 if "links" in offen else -z + WAND, -e + WAND, xb + 1 if "rechts" in offen else br + z - WAND,
         H + e - WAND),
        (-z + WAND, min(-lu, -e) - 1 if "unten" in offen else -e + WAND, br + z - WAND,
         max(H + lo, H + e) + 1 if "oben" in offen else H + e - WAND),
    ]
    xs = sorted({round(v, 6) for r in aussen + hohl for v in (r[0], r[2])})
    ys = sorted({round(v, 6) for r in aussen + hohl for v in (r[1], r[3])})

    def klasse(x, y):
        if not _in(aussen, x, y):
            return AUSSEN
        return HOHL if _in(hohl, x, y) else WANDZELLE

    K = [[klasse((xs[i] + xs[i + 1]) / 2, (ys[j] + ys[j + 1]) / 2) for j in range(len(ys) - 1)]
         for i in range(len(xs) - 1)]
    zellen = [((xs[i], ys[j], xs[i + 1], ys[j + 1]), K[i][j]) for i in range(len(xs) - 1) for j in range(len(ys) - 1)]

    # Wand-Innenflächen (typ, c, s, e): typ = Lage der Wand zum Innenraum, c = Koordinate, s..e entlang
    roh = []
    for i in range(1, len(xs) - 1):
        for j in range(len(ys) - 1):
            paar = (K[i - 1][j], K[i][j])
            if paar == (WANDZELLE, HOHL):
                roh.append(("links", xs[i], ys[j], ys[j + 1]))
            elif paar == (HOHL, WANDZELLE):
                roh.append(("rechts", xs[i], ys[j], ys[j + 1]))
    for j in range(1, len(ys) - 1):
        for i in range(len(xs) - 1):
            paar = (K[i][j - 1], K[i][j])
            if paar == (WANDZELLE, HOHL):
                roh.append(("unten", ys[j], xs[i], xs[i + 1]))
            elif paar == (HOHL, WANDZELLE):
                roh.append(("oben", ys[j], xs[i], xs[i + 1]))
    roh.sort()
    flaechen = []
    for f in roh:
        if flaechen and flaechen[-1][:2] == f[:2] and abs(flaechen[-1][3] - f[2]) < 1e-6:
            flaechen[-1] = (f[0], f[1], flaechen[-1][2], f[3])
        else:
            flaechen.append(f)

    # vorspringende Wandecken in den Innenraum (Innenecken zwischen zwei Abgängen): (x, y, sx, sy) – s = Richtung der Wand
    pfosten = []
    for i in range(1, len(xs) - 1):
        for j in range(1, len(ys) - 1):
            q = {(-1, -1): K[i - 1][j - 1], (1, -1): K[i][j - 1], (-1, 1): K[i - 1][j], (1, 1): K[i][j]}
            wand = [k for k, v in q.items() if v == WANDZELLE]
            if len(wand) == 1 and sum(v == HOHL for v in q.values()) == 3:
                pfosten.append((xs[i], ys[j], *wand[0]))

    bbox = (min(r[0] for r in aussen), min(r[1] for r in aussen), max(r[2] for r in aussen), max(r[3] for r in aussen))
    return dict(offen=offen, aussen=aussen, hohl=hohl, zellen=zellen, klasse=klasse, flaechen=flaechen,
                pfosten=pfosten, bbox=bbox, br=br, z=z, e=e)


def _rechteck_abstand(r, px, py):
    dx = max(r[0] - px, 0, px - r[2])
    dy = max(r[1] - py, 0, py - r[3])
    return math.hypot(dx, dy)


def _ueberlappt(a, b):
    return a[0] < b[2] - 1e-6 and b[0] < a[2] - 1e-6 and a[1] < b[3] - 1e-6 and b[1] < a[3] - 1e-6


def _ragt_heraus(lay, r):
    x0, y0, x1, y1 = lay["bbox"]
    if r[0] < x0 - 1e-6 or r[1] < y0 - 1e-6 or r[2] > x1 + 1e-6 or r[3] > y1 + 1e-6:
        return True
    return any(k == AUSSEN and _ueberlappt(r, z) for z, k in lay["zellen"])


def _zungen(lay, f):
    """Zungen-Segmente auf einer Wandfläche: an offenen Enden ZUNGE_RAND, an Ecken ZUNGE_ECK Abstand."""
    typ, c, s, e = f
    nx, ny = NORMALE[typ]

    def einzug(pos, d):
        if typ in ("links", "rechts"):
            x, y = c + nx * 0.01, pos + d * 0.01
        else:
            x, y = pos + d * 0.01, c + ny * 0.01
        return ZUNGE_RAND if lay["klasse"](x, y) == AUSSEN else ZUNGE_ECK
    return segmente(s + einzug(s, -1), e - einzug(e, 1))


def _eckstuetzen(lay):
    """Eckstützen (x0, y0, x1, y1) an Innenecken, an denen eine der beiden Wände keine Rastzunge trägt."""
    stuetzen = []
    schritte = [k * 0.1 for k in range(int(WAND / 0.1) + 1)]
    versatz = sorted(((tx, ty) for tx in schritte for ty in schritte), key=lambda t: (t[0] + t[1], t))
    for px, py, sx, sy in lay["pfosten"]:
        anliegend = [f for f in lay["flaechen"]
                     if (f[0] in ("unten", "oben") and abs(f[1] - py) < 1e-6 and min(abs(f[2] - px), abs(f[3] - px)) < 1e-6)
                     or (f[0] in ("links", "rechts") and abs(f[1] - px) < 1e-6 and min(abs(f[2] - py), abs(f[3] - py)) < 1e-6)]
        if anliegend and all(_zungen(lay, f) for f in anliegend):
            continue
        # Quadrat von der Wand-Außenecke in den Innenraum; ragt es aus dem Teil, so weit nach innen schieben wie nötig
        ox, oy = px + sx * WAND, py + sy * WAND
        for tx, ty in versatz:
            cx, cy = ox - sx * tx, oy - sy * ty
            r = (min(cx, cx - sx * ECK_STUETZE), min(cy, cy - sy * ECK_STUETZE),
                 max(cx, cx - sx * ECK_STUETZE), max(cy, cy - sy * ECK_STUETZE))
            if not _ragt_heraus(lay, r):
                stuetzen.append(r)
                break
    return stuetzen


def _abzweig_loecher(lay, H, sperr, versatz=(0.0, 0.0)):
    hb, hl = (LOCH_B + LOCH_SPIEL) / 2, (LOCH_L + LOCH_SPIEL) / 2
    rand_offen = 3.0
    phase = y_phase_kanal(H)
    x0, y0, x1, y1 = lay["bbox"]
    wandzellen = [z for z, k in lay["zellen"] if k == WANDZELLE]
    hindernisse = wandzellen + list(sperr)
    j_a, j_e = math.floor((x0 - RASTER) / RASTER) - 1, math.ceil(x1 / RASTER) + 1
    m_a, m_e = math.floor((y0 - RASTER) / RASTER) - 3, math.ceil(y1 / RASTER) + 1

    def passt(px, py):
        if _ragt_heraus(lay, (px - hb - rand_offen, py - hl - rand_offen, px + hb + rand_offen, py + hl + rand_offen)):
            return False
        return all(_rechteck_abstand(r, px, py) >= FREI_R - 1e-6 for r in hindernisse)

    def loecher(par, hx=0.0, hy=0.0):
        pts = []
        for j in range(j_a, j_e + 1):
            px = RASTER / 2 + j * RASTER - TEIL_SPALT / 2 + hx
            for m in range(m_a, m_e + 1):
                if (j + m) % 2 != par:
                    continue
                py = RASTER / 2 + phase + m * RASTER + hy
                if passt(px, py):
                    pts.append((px, py))
        return pts

    par = _paritaet_waehlen([loecher(0), loecher(1)])
    return loecher(par, *versatz)


def _grundplatte(rechtecke, z0, h):
    wp = None
    for r in rechtecke:
        b = cq.Workplane("XY").box(r[2] - r[0], r[3] - r[1], h, centered=False).translate((r[0], r[1], z0))
        wp = b if wp is None else wp.union(b)
    return wp.clean()


def _ecken_runden(wp, r):
    """Senkrechte Außenkanten runden; Kanten, an denen das nicht geht (sehr kurze Stufen), bleiben scharf."""
    try:
        return wp.edges("|Z").fillet(r)
    except Exception:  # noqa: BLE001
        pass
    lagen = [(e.Center().x, e.Center().y) for e in wp.edges("|Z").vals()]
    for x, y in lagen:
        try:
            neu = wp.edges("|Z").edges(cq.selectors.BoxSelector((x - 0.01, y - 0.01, -1e3), (x + 0.01, y + 0.01, 1e3))).fillet(r)
            if neu.val().isValid():
                wp = neu
        except Exception:  # noqa: BLE001
            pass
    return wp


def abzweig(art, spalten, hoehe, tiefe, boden, richtung, kabel, lueftung, platte, lv, lh, versatz=(0.0, 0.0),
            angeschnitten=False):
    H, T = hoehe, tiefe
    lay = abzweig_layout(art, richtung, spalten, H, lv, lh)
    klemm = klemmdicke(platte)
    flaechen = lay["flaechen"]

    # ---------------- Unterteil ----------------
    aussen = _ecken_runden(_grundplatte(lay["aussen"], 0, T), RADIUS)
    unterteil = aussen.cut(_grundplatte(lay["hohl"], boden, T + 1))

    for f in flaechen:
        typ, c, s, e = f
        unterteil = unterteil.union(an_flaeche(prisma(wulst_profil(T), e - s), typ, s, e - s, c))

    sperr = _eckstuetzen(lay)
    for rx0, ry0, rx1, ry1 in sperr:
        stuetze = (cq.Workplane("XY").box(rx1 - rx0, ry1 - ry0, T - boden + 0.5, centered=False)
                   .translate((rx0, ry0, boden - 0.5)).intersect(aussen))
        loch = (cq.Workplane("XY").workplane(offset=T - STIFT_L - 0.5)
                .center((rx0 + rx1) / 2, (ry0 + ry1) / 2).circle(STIFT_LOCH / 2).extrude(STIFT_L + 1.5))
        unterteil = unterteil.union(stuetze).cut(loch)

    def durch_wand(f, mitte, breite, hoehe_, z0):
        """Quader durch die Wand der Fläche f (Breite entlang der Wand)."""
        typ, c, _, _ = f
        if typ in ("links", "rechts"):
            x = c - WAND - 1 if typ == "links" else c - 1
            return cq.Workplane("XY").box(WAND + 2, breite, hoehe_, centered=False).translate((x, mitte - breite / 2, z0))
        y = c - WAND - 1 if typ == "unten" else c - 1
        return cq.Workplane("XY").box(breite, WAND + 2, hoehe_, centered=False).translate((mitte - breite / 2, y, z0))

    # Hebelkerbe zum Öffnen: außen an der längsten Wand, mittig
    if flaechen:
        f = max(flaechen, key=lambda f: f[3] - f[2])
        kerbe = durch_wand(f, (f[2] + f[3]) / 2, 10.0, 1.5, T - 1.5)
        # nach außen schieben, sodass nur der äußere 1 mm der Wand weggenommen wird
        n = NORMALE[f[0]]
        unterteil = unterteil.cut(kerbe.translate((-n[0] * (WAND + 1 - 1.0), -n[1] * (WAND + 1 - 1.0), 0)))

    # Kabelöffnungen
    x_min, y_min = lay["bbox"][0], lay["bbox"][1]
    for spec in kabel:
        wand, kw, kh2, pos = parse_kabel(spec)
        if kh2 > T - boden - D_ZUNGE - 1:
            raise ParameterFehler(tr("Kabelöffnung '{spec}': zu hoch, max. {h} mm bei dieser Tiefe.").format(
                spec=spec, h=_z(f"{T - boden - D_ZUNGE - 1:.1f}")))
        kand = [f for f in flaechen if f[0] == wand and f[3] - f[2] >= kw]
        if not kand:
            lang = max([f[3] - f[2] for f in flaechen if f[0] == wand], default=0)
            if lang < 5:
                raise ParameterFehler(tr("Kabelöffnung '{spec}': keine Wand '{wand}' bei diesem Teil.").format(
                    spec=spec, wand=tr(wand)))
            raise ParameterFehler(tr("Kabelöffnung '{spec}': breiter als die Wand ({b} mm).").format(
                spec=spec, b=_z(f"{lang:.1f}")))
        if pos is None:
            f = max(kand, key=lambda f: f[3] - f[2])
            mitte = (f[2] + f[3]) / 2
        else:
            p = pos + (x_min if wand in ("unten", "oben") else y_min)
            f = min(kand, key=lambda f: 0 if f[2] <= p <= f[3] else min(abs(p - f[2]), abs(p - f[3])))
            mitte = min(max(p, f[2] + kw / 2), f[3] - kw / 2)
        unterteil = unterteil.cut(durch_wand(f, mitte, kw, kh2, boden))

    # Langlöcher + Freiräume für Verbinder/Abdeckung
    pts = _abzweig_loecher(lay, H, sperr, versatz)
    if not pts and versatz != (0.0, 0.0):
        raise ParameterFehler(tr("In dieser Lage auf der Platte ist kein Verbinder möglich – Verschiebung ändern "
                                 "oder Höhe bzw. Spalten vergrößern."))
    if not pts:
        raise ParameterFehler(tr("Kein Platz für einen Verbinder – Spalten, Höhe oder Länge der Abgänge vergrößern."))
    zusatz = []
    if angeschnitten:
        hb, hl = (LOCH_B + LOCH_SPIEL) / 2, (LOCH_L + LOCH_SPIEL) / 2
        hindernisse = [z for z, k in lay["zellen"] if k == WANDZELLE] + list(sperr)

        def passt_offen(px, py):
            # schneidet das Teil an (mind. 1 mm) und der Freiraum hält Abstand zu allen Wänden -> nur an Ausgängen
            schneidet = any(min(r[2], px + hb) - max(r[0], px - hb) >= 1.0 and
                            min(r[3], py + hl) - max(r[1], py - hl) >= 1.0 for r in lay["aussen"])
            return schneidet and all(_rechteck_abstand(r, px, py) >= FREI_R - 1e-6 for r in hindernisse)
        zusatz = angeschnittene_loecher(pts, lay["bbox"], passt_offen)
    unterteil = loecher_schneiden(unterteil, pts + zusatz, boden, klemm)

    # ---------------- Deckel ----------------
    deckel = _ecken_runden(_grundplatte(lay["aussen"], T, DECKEL), RADIUS)
    try:
        deckel = deckel.faces(">Z").edges().chamfer(DECKEL_FASE)
    except Exception:  # noqa: BLE001 – sehr kurze Stufen: ohne Fase
        pass
    for f in flaechen:
        typ, c, _, _ = f
        for s, l in _zungen(lay, f):
            deckel = deckel.union(an_flaeche(prisma(zungen_profil(T), l), typ, s, l, c))
    for rx0, ry0, rx1, ry1 in sperr:
        stift = (cq.Workplane("XY").workplane(offset=T - STIFT_L)
                 .center((rx0 + rx1) / 2, (ry0 + ry1) / 2).circle(STIFT_D / 2).extrude(STIFT_L + 0.01)
                 .faces("<Z").edges().chamfer(0.5))
        deckel = deckel.union(stift)
    if lueftung:
        br, z = lay["br"], lay["z"]
        deckel = lueftungsschlitze(deckel, br / 2, H / 2, br + 2 * z - 2 * WAND, H + 2 * lay["e"] - 2 * WAND, T)

    # in positive Koordinaten verschieben (Ecke links unten = 0,0)
    dx, dy = -x_min, -y_min
    unterteil = unterteil.translate((dx, dy, 0))
    deckel = deckel.translate((dx, dy, 0))
    pts = [(round(x + dx, 6), round(y + dy, 6)) for x, y in pts]
    x0, y0, x1, y1 = lay["bbox"]
    return unterteil, deckel, pts, (x1 - x0, y1 - y0, T)


# --------------------------------------------------------------------------------------
# Verbinder + Abdeckung (Verriegelung) – nachgebaut nach Verbinder.stl / Abdeckung_Verbinder.3mf
# (Abweichung zu den Originalen: 95 % der Oberfläche < 0,2 mm)
# --------------------------------------------------------------------------------------
def _stirnkanten_runden(wp, r):
    """Umrisskanten der Stirnflächen (±Y) runden; Kanten auf dem Druckbett (z=0) bleiben scharf."""
    kanten = [e for f in wp.faces("<Y or >Y").vals() for e in f.Edges()
              if not (e.Center().z < 0.01 and e.BoundingBox().zlen < 0.01)]
    return cq.Workplane("XY").add(wp.val().fillet(r, kanten))


def verbinder_druck():
    """Ein Verbinder in Drucklage: liegt flach, Länge in +Y (dicker Flansch bei y=0), X 0..15, Z 0..4,95."""
    L, h = FLANSCH_L, STEG_H
    # dicker Flansch: oben halbrund, unten 45°-Fasen (stützenfrei druckbar)
    dick = cq.Workplane("XZ").center(L / 2, h / 2).slot2D(L, h).extrude(-FLANSCH_AUSSEN)
    f = h / 2 + 0.025
    keil = (cq.Workplane("XZ").polyline([(-1, -1), (f + 1, -1), (-1, f + 1)]).close().extrude(-20)
            .translate((0, -5, 0)))
    dick = _stirnkanten_runden(dick.cut(keil).cut(keil.mirror("YZ", (L / 2, 0, 0))), 0.4)
    # dünner Flansch: oben R1, unten Fase 0,5
    duenn = (cq.Workplane("XZ").polyline([(0.5, 0), (L - 0.5, 0), (L, 0.5), (L, h), (0, h), (0, 0.5)]).close()
             .extrude(-FLANSCH_INNEN).translate((0, FLANSCH_AUSSEN + STEG_L, 0)))
    duenn = _stirnkanten_runden(duenn.edges("|Y and >Z").fillet(1.0), 0.4)
    # Steg: rund Ø5, unten 45° mit 1 mm Auflage
    steg = (cq.Workplane("XZ").center(L / 2, h / 2).circle(STEG_D / 2).extrude(-(STEG_L + 1.0))
            .translate((0, FLANSCH_AUSSEN - 0.5, 0))
            .intersect(cq.Workplane("XY").box(L, 30, h, centered=False).translate((0, -5, 0))))
    for sx in (1, -1):
        steg = steg.cut(cq.Workplane("XZ").polyline([(L / 2 + sx * 0.5, 0), (L / 2 + sx * 4.5, 4.0), (L / 2 + sx * 6, 4.0),
                                                     (L / 2 + sx * 6, -1), (L / 2 + sx * 0.5, -1)]).close()
                        .extrude(-30).translate((0, -5, 0)))
    return dick.union(steg).union(duenn)


def _abdeckung_roh():
    """Abdeckung mit Zapfen nach unten: Zapfen z 0..7,8, Scheibe 7,8..11,6, Mitte bei x=y=0.
    Nut (für den dünnen Flansch) in X, Zapfen in ±Y."""
    z0 = ZAPFEN_L
    teil = (cq.Workplane("XY").workplane(offset=z0).circle(ABD_D / 2).extrude(ABD_H)
            .faces(">Z").edges().fillet(1.8).faces("<Z").edges().chamfer(0.5))
    teil = teil.cut(cq.Workplane("XY").box(FLANSCH_L + 0.1, NUT_B, NUT_H + 1, centered=(True, True, False))
                    .translate((0, 0, z0 - 1)))
    r = ABD_D / 2
    for s in (1, -1):   # Hebelkerben (V-Nut) zum Abziehen
        teil = teil.cut(cq.Workplane("YZ").polyline([(s * (r + 0.1), 8.45), (s * (r - 0.5), 9.1), (s * (r + 0.1), 9.75)])
                        .close().extrude(10, both=True))
    rz = ZAPFEN_B / 2
    ya, ye = ZAPFEN_Y
    for s in (1, -1):
        fuss = (cq.Workplane("XY").center(0, s * (ya + ye - rz) / 2).rect(ZAPFEN_B, ye - rz - ya).extrude(z0 + 0.01)
                .union(cq.Workplane("XY").center(0, s * (ye - rz)).circle(rz).extrude(z0 + 0.01)))
        fuss = fuss.edges(cq.selectors.BoxSelector((-3, s * ya - 0.1, -1), (3, s * ya + 0.1, z0 + 1))).edges("|Z").fillet(0.4)
        fuss = fuss.faces("<Z").edges().chamfer(0.4)
        nase = (cq.Workplane("YZ").polyline([(s * 2.52, 0.5), (s * 2.35, 1.5), (s * 2.52, 2.5)]).close()
                .extrude(ZAPFEN_B / 2 - 0.2, both=True))     # kleine Rastnase innen
        teil = teil.union(fuss).union(nase)
    return teil


def abdeckung_druck():
    """Eine Abdeckung in Drucklage: gewölbte Oberseite aufs Bett, Zapfen nach oben."""
    return _abdeckung_roh().rotate((0, 0, 0), (1, 0, 0), 180).translate((0, 0, ZAPFEN_L + ABD_H))


def _verteilt(einer, pts):
    if not pts:
        return None
    return cq.Workplane("XY").add(cq.Compound.makeCompound([einer.translate((x, y, 0)).val() for x, y in pts]))


def verbinder(pts, platte=PLATTE):
    """Verbinder in verriegelter Einbaulage (Flansche quer = in X): dünner Flansch in der Mulde auf der Rückwand,
    dicker Flansch hinter der Lochplatte."""
    z_steg = klemmdicke(platte) - STEG_L                 # Stegunterseite = Rückseite der Lochplatte - Spiel
    einer = (verbinder_druck().rotate((0, 0, 0), (1, 0, 0), 90)
             .translate((-FLANSCH_L / 2, STEG_H / 2, z_steg - FLANSCH_AUSSEN)))
    return _verteilt(einer, pts)


def abdeckung(pts, platte=PLATTE):
    """Abdeckung (Verriegelung) in Einbaulage über dem Verbinder."""
    return _verteilt(_abdeckung_roh().translate((0, 0, klemmdicke(platte) - ZAPFEN_L)), pts)


def export_verbinder(ordner):
    """Je ein Verbinder und eine Verriegelung in Drucklage als STEP."""
    os.makedirs(ordner, exist_ok=True)
    p1 = os.path.join(ordner, "verbinder.step")
    p2 = os.path.join(ordner, "verriegelung.step")
    cq.exporters.export(verbinder_druck(), p1)
    cq.exporters.export(abdeckung_druck(), p2)
    return p1, p2


BAUGRUPPE_FARBEN = {"unterteil": (0.3, 0.55, 0.85), "deckel": (0.92, 0.62, 0.25), "verbinder": (0.25, 0.25, 0.28),
                    "abdeckung": (0.85, 0.85, 0.85)}


def export_baugruppe(unterteil, deckel, pts, name, ordner, platte=PLATTE, farben=None):
    """Baugruppe in Einbaulage (Unterteil + Deckel + Verbinder) als eine STEP-Datei.
    farben: {unterteil/deckel/verbinder/abdeckung: (r, g, b) 0–1}, sonst Standardfarben."""
    f = {**BAUGRUPPE_FARBEN, **(farben or {})}
    os.makedirs(ordner, exist_ok=True)
    asm = cq.Assembly(name=name)
    asm.add(unterteil, name="Unterteil", color=cq.Color(*f["unterteil"]))
    asm.add(deckel, name="Deckel", color=cq.Color(*f["deckel"]))
    v = verbinder(pts, platte)
    if v is not None:
        asm.add(v, name="Verbinder", color=cq.Color(*f["verbinder"]))
        asm.add(abdeckung(pts, platte), name="Abdeckung", color=cq.Color(*f["abdeckung"]))
    p = os.path.join(ordner, f"{name}_baugruppe.step")
    asm.export(p)
    return p


def export(unterteil, deckel, name, ordner, dims):
    os.makedirs(ordner, exist_ok=True)
    B, H, T = dims
    # Deckel in Drucklage: Oberseite aufs Druckbett
    deckel_druck = deckel.rotate((0, 0, 0), (1, 0, 0), 180).translate((0, H, T + DECKEL))
    p1 = os.path.join(ordner, f"{name}_unterteil.step")
    p2 = os.path.join(ordner, f"{name}_deckel.step")
    cq.exporters.export(unterteil, p1)
    cq.exporters.export(deckel_druck, p2)
    return p1, p2


def auto_name(art, spalten, hoehe, tiefe, richtung=None, abgang_v=0.0, abgang_h=0.0, versatz_x=0.0, versatz_y=0.0,
              angeschnitten=False, platine=None):
    n = f"{art}_{spalten}sp_{hoehe:g}h_{tiefe:g}t"
    if art in ABZWEIGE:
        n += f"_L{abgang_text(abgang_v)}x{abgang_text(abgang_h)}"
    n += f"_{richtung}" if richtung else ""
    if loch_versatz(versatz_x, versatz_y) != (0.0, 0.0):
        n += f"_versatz{versatz_x:+g}x{versatz_y:+g}"
    n += "_endloecher" if angeschnitten else ""
    pl = platine_normal(platine) if art == "gehaeuse" else None
    if pl:
        v = pl["vorlage"] if pl["vorlage"] in PLATINEN and pl["vorlage"] != "eigen" else \
            f"{pl['b']:g}x{pl['h']:g}"
        n += f"_platine-{v}"
        if pl["drehung"]:
            n += f"-r{pl['drehung']}"
        if pl["dx"] or pl["dy"]:
            n += f"{pl['dx']:+g}{pl['dy']:+g}"
    return n


def main():
    ap = argparse.ArgumentParser(description="Skadis Kabelkanal / Gehäuse mit Klick-Deckel als STEP erzeugen")
    ap.add_argument("art", choices=list(RICHTUNGEN))
    ap.add_argument("--spalten", type=int, required=True,
                    help="Breite in Skadis-Spalten (je 20 mm); Abzweige: Breite des senkrechten Abgangs")
    ap.add_argument("--hoehe", type=float, required=True,
                    help="Höhe an der Wand in mm (Vielfache von 20 lassen sich lückenlos stapeln); "
                         "Abzweige: Breite des waagerechten Abgangs")
    ap.add_argument("--laenge-senkrecht", dest="abgang_v", type=float, default=20.0,
                    help="Abzweige: Länge der senkrechten Abgänge in mm (Standard 20)")
    ap.add_argument("--laenge-waagerecht", dest="abgang_h", type=float, default=20.0,
                    help="Abzweige: Länge der waagerechten Abgänge in mm, ab Rasterkante des senkrechten Kanals (Standard 20)")
    ap.add_argument("--tiefe", type=float, default=None, help="Aufbautiefe inkl. Rückwand, ohne Deckel, mm (Standard: Kanal 25, Gehäuse 40)")
    ap.add_argument("--boden", type=float, default=3.0, help="Stärke der Rückwand in mm (an den Verbindern wird sie auf Klemmdicke ausgemuldet)")
    ap.add_argument("--platte", type=float, default=PLATTE, help="Dicke der Skadis-Lochplatte in mm")
    ap.add_argument("--verbinder", action="store_true", help="zusätzlich je 1 Verbinder + 1 Verriegelung (Drucklage) als STEP")
    ap.add_argument("--baugruppe", action="store_true", help="zusätzlich Baugruppe (Einbaulage, mit Verbindern) als STEP")
    ap.add_argument("--richtung", default=None,
                    help="Kanal: vertikal|horizontal; Winkel: offene Seiten unten_rechts|unten_links|oben_rechts|oben_links; "
                         "T-Stück: Abzweig unten|oben|links|rechts")
    ap.add_argument("--kabel", action="append", default=[], help="Kabelöffnung, z.B. unten:14x8 oder links:20x10@40 (mehrfach möglich)")
    ap.add_argument("--lueftung", action="store_true", help="Lüftungsschlitze im Deckel")
    ap.add_argument("--versatz-x", dest="versatz_x", type=float, default=0.0,
                    help="Teil auf der Lochplatte nach rechts (+) / links (-) verschieben, mm (10 = halbe, 20 = ganze Spalte)")
    ap.add_argument("--versatz-y", dest="versatz_y", type=float, default=0.0,
                    help="Teil auf der Lochplatte nach oben (+) / unten (-) verschieben, mm (10 = halbe, 20 = ganze Zeile)")
    ap.add_argument("--angeschnitten", action="store_true",
                    help="zusätzlich unvollständige Langlöcher an offenen Enden/Ausgängen (ohne Verbinder)")
    ap.add_argument("--platine", default=None,
                    help="Gehäuse: Abstandsbolzen für eine Platine – Vorlage (" + ", ".join(k for k in PLATINEN if k != "eigen")
                         + ") oder eigene als BxH:LXxLY (Platine x Lochabstand, mm), z.B. 60x40:50x30")
    ap.add_argument("--platine-lage", default="0,0", help="Platinenmitte relativ zur Gehäusemitte: DX,DY in mm")
    ap.add_argument("--platine-drehung", type=int, default=0, choices=[0, 90, 180, 270])
    ap.add_argument("--bolzen-hoehe", type=float, default=PLATINE_STANDARD["bolzen"],
                    help="Höhe der Abstandsbolzen über der Rückwand, mm")
    ap.add_argument("--befestigung", default=None, choices=list(BEFESTIGUNGEN),
                    help="Bohrung der Bolzen (Standard: passend zur Vorlage)")
    ap.add_argument("--bauteilhoehe", type=float, default=PLATINE_STANDARD["bauteile"],
                    help="Höhe der Bauteile über der Platine (Prüfung gegen den Deckel), mm")
    ap.add_argument("--name", default=None, help="Dateiname (Standard automatisch)")
    ap.add_argument("--ordner", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "ausgabe"))
    a = ap.parse_args()
    i18n.set_language("auto")

    tiefe = a.tiefe if a.tiefe is not None else (40.0 if a.art == "gehaeuse" else 25.0)
    platine = None
    if a.platine:
        try:
            dx, dy = (float(v) for v in a.platine_lage.split(","))
            if a.platine in PLATINEN:
                platine = dict(vorlage=a.platine)
            else:
                groesse, abstand = a.platine.lower().split(":")
                b, h = (float(v) for v in groesse.split("x"))
                lx, ly = (float(v) for v in abstand.split("x"))
                platine = dict(vorlage="eigen", b=b, h=h, lx=lx, ly=ly)
        except ValueError:
            raise SystemExit("Fehler: --platine VORLAGE oder BxH:LXxLY, --platine-lage DX,DY")
        platine.update(dx=dx, dy=dy, drehung=a.platine_drehung, bolzen=a.bolzen_hoehe, bauteile=a.bauteilhoehe,
                       befestigung=a.befestigung or PLATINEN[platine["vorlage"]][4])
    if a.art in ("gehaeuse", "kreuz"):
        a.richtung = None
    elif a.richtung is None:
        a.richtung = RICHTUNGEN[a.art][0]
    elif a.richtung not in RICHTUNGEN[a.art]:
        raise SystemExit(f"Fehler: --richtung für {a.art}: {', '.join(RICHTUNGEN[a.art])}")
    name = a.name or auto_name(a.art, a.spalten, a.hoehe, tiefe, a.richtung, a.abgang_v, a.abgang_h, a.versatz_x, a.versatz_y,
                               a.angeschnitten, platine)
    try:
        u, d, pts, dims = bauteil(a.art, a.spalten, a.hoehe, tiefe, a.boden, a.richtung, a.kabel, a.lueftung, a.platte,
                                  a.abgang_v, a.abgang_h, a.versatz_x, a.versatz_y, a.angeschnitten, platine)
    except ParameterFehler as e:
        raise SystemExit(f"Fehler: {e}")
    p1, p2 = export(u, d, name, a.ordner, dims)
    B, H, T = dims
    print(f"{name}: {B:.1f} x {H:.1f} x {T:.1f} mm (+{DECKEL} mm Deckel), {len(pts)} Langlöcher")
    print("  ", p1)
    print("  ", p2)
    if a.baugruppe:
        print("  ", export_baugruppe(u, d, pts, name, a.ordner, a.platte))
    if a.verbinder:
        for p in export_verbinder(a.ordner):
            print("  ", p)


if __name__ == "__main__":
    main()
