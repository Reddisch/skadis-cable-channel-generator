"""
Anordnung auf einer IKEA-Skadis-Lochplatte – das Hauptfenster des Programms (Start: skadis_gui.py).

Teile kommen aus dem Teil-Editor (skadis_gui.Hauptfenster, „Zur Anordnung hinzufügen“) oder aus dem
Zeichenfenster (kanal_zeichnen.py: Kanalform am Raster zusammenklicken). Sie werden auf eine Lochplatte gesetzt und dort mit der Maus oder den
Pfeiltasten verschoben (Einrasten in ganzen oder halben Spalten/Zeilen). An jeder Stelle bekommt ein Teil
automatisch die Lochlage, bei der seine Langlöcher auf Löcher der Platte treffen (wie „Lage auf der Platte“
im Hauptfenster). Überlappungen, überstehende Teile und Verbinder ohne Plattenloch werden rot markiert.

Leistung: Die CAD-Berechnung (CadQuery) läuft je Teil-Variante einmal im Hintergrund und wird als Dreiecksnetz
zwischengespeichert (Speicher + Festplatte). Verschieben ändert nur die Lage der Grafik-Objekte. Die Lochplatte
wird direkt als Dreiecksnetz erzeugt (kein CAD).

Koordinaten: Platte links unten = (0, 0), Löcher bei (10 + 20 i, 10 + 20 j) mit i + j gerade.
Ein Teil liegt mit seiner linken unteren Ecke bei (x, y).
"""

import copy
import csv
import hashlib
import json
import math
import os
import queue
import sys
import tempfile
import traceback

import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets

from vtkmodules.qt.QVTKRenderWindowInteractor import QVTKRenderWindowInteractor
from vtkmodules.vtkFiltersCore import vtkFeatureEdges, vtkPolyDataNormals
from vtkmodules.vtkInteractionStyle import vtkInteractorStyleTrackballCamera
from vtkmodules.vtkRenderingCore import vtkActor, vtkPolyDataMapper, vtkPropPicker, vtkRenderer

import cadquery as cq
import i18n
import skadis
import skadis_gui as gui
from i18n import T

RASTER = skadis.RASTER
# (Name, Spalten, Zeilen, Lochmuster, Rand): Spalten/Zeilen = Rasterfelder (20 mm) mit den Lochreihen; Lochmuster 0 =
# Loch im Feld links unten, 1 = Feld links unten ohne Loch; Rand = zusätzlicher Vollrand ringsum (mm).
# IKEA-Platten: alle vier Ecken ohne Loch, Lochmitten 20 mm vom Rand – 76 × 56 = 37 × 27 Lochreihen (nachgezählt),
# 56 × 56 = 27 × 27, 36 × 56 = 17 × 27 (beide nach IKEA-Produktbildern).
PLATTEN = [("IKEA Skådis 36 × 56 cm", 17, 27, 1, 10.0), ("IKEA Skådis 56 × 56 cm", 27, 27, 1, 10.0),
           ("IKEA Skådis 76 × 56 cm", 37, 27, 1, 10.0), ("eigene Größe", None, None, 0, 0.0)]


# Wandbefestigung der IKEA-Platten: runde Kappen auf diesen Lochpositionen (Spalte, Zeile ab 0 links unten), laut
# IKEA-Produktbildern (36 × 56, 56 × 56); für die 76 × 56 wie bei der 56 × 56 angenommen.
BEFESTIGUNG = {(17, 27): [(1, 26), (15, 26), (1, 0), (15, 0)],
               (27, 27): [(1, 26), (25, 26), (0, 1), (26, 1)],
               (37, 27): [(1, 26), (35, 26), (0, 1), (36, 1)]}
KAPPE_D, KAPPE_H = 16.0, 3.0         # Kappe: Durchmesser, Höhe vor der Platte (mm)


def befestigung_mitten(spalten, zeilen):
    """Mitten (mm) der Wandbefestigungs-Kappen dieser Platte (leer bei eigenen Größen)."""
    return [(RASTER / 2 + i * RASTER, RASTER / 2 + j * RASTER) for i, j in BEFESTIGUNG.get((spalten, zeilen), [])]


def auf_kappe(rechtecke, x, y, kappen):
    """Liegt ein Teil (Rechtecke, verschoben um x/y) auf einer Kappe?"""
    r = KAPPE_D / 2
    for kx, ky in kappen:
        for a in rechtecke:
            dx = max(a[0] + x - kx, 0.0, kx - (a[2] + x))
            dy = max(a[1] + y - ky, 0.0, ky - (a[3] + y))
            if dx * dx + dy * dy < r * r - 1e-6:
                return True
    return False


def platten_form(spalten, zeilen):
    """(Lochmuster, Rand) einer Platte dieser Größe – eigene Größen: Loch links unten, kein Zusatzrand."""
    return next(((m, r) for _, s, z, m, r in PLATTEN if (s, z) == (spalten, zeilen)), (0, 0.0))
FARBE_WAHL = (0.45, 0.78, 1.0)       # ausgewähltes Teil
FARBE_FEHLER = (0.90, 0.32, 0.28)    # Überlappung / Fehler
KANTE_WAHL = (1.0, 0.85, 0.2)
DECKEL_WAHL = (1.0, 0.86, 0.45)     # Deckel des ausgewählten Teils
CACHE = os.path.join(os.environ.get("LOCALAPPDATA") or tempfile.gettempdir(), "SkadisGenerator", "netzcache")
_CODE = hashlib.sha1(open(skadis.__file__, "rb").read()).hexdigest()[:12]   # neue skadis.py -> neuer Cache


# --------------------------------------------------------------------------------------
# Lochplatte als Dreiecksnetz (echte Langlöcher, ohne CAD)
# --------------------------------------------------------------------------------------
def platten_netz(spalten, zeilen, dicke, z_vorne, kappen=()):
    """Platte 0..spalten*20 × 0..zeilen*20 (plus Zusatzrand), Vorderseite bei z_vorne, Langlöcher 5 × 15 mm
    senkrecht."""
    muster, rand = platten_form(spalten, zeilen)
    n = 32
    w = np.arange(n) * 2 * math.pi / n
    c, s = np.cos(w), np.sin(w)
    # Strahl vom Zellmittelpunkt: Schnitt mit dem Quadrat (Zelle 20 × 20) und mit dem Langloch
    t_q = (RASTER / 2) / np.maximum(np.abs(c), np.abs(s))
    a, g = skadis.LOCH_B / 2, skadis.LOCH_L / 2 - skadis.LOCH_B / 2      # Radius, halbe Länge des geraden Stücks
    with np.errstate(divide="ignore", invalid="ignore"):
        t_gerade = np.where(np.abs(c) > 1e-12, a / np.abs(c), np.inf)
    dc = g * np.abs(s)
    t_bogen = dc + np.sqrt(np.maximum(dc ** 2 - g ** 2 + a ** 2, 0))
    t_l = np.where(np.abs(s) * t_gerade <= g + 1e-9, t_gerade, t_bogen)
    q = np.stack([c * t_q, s * t_q], 1)
    lo = np.stack([c * t_l, s * t_l], 1)
    zv, zh = z_vorne, z_vorne - dicke
    # Vorlage Lochzelle: 0..n-1 Quadrat vorn, n..2n-1 Loch vorn, 2n.. Quadrat hinten, 3n.. Loch hinten
    vl = np.vstack([np.c_[q, np.full(n, zv)], np.c_[lo, np.full(n, zv)],
                    np.c_[q, np.full(n, zh)], np.c_[lo, np.full(n, zh)]])
    k = np.arange(n)
    k1 = (k + 1) % n
    tl = np.vstack([np.c_[k, k1, n + k1], np.c_[k, n + k1, n + k],                       # vorn
                    np.c_[2 * n + k, 3 * n + k1, 2 * n + k1], np.c_[2 * n + k, 3 * n + k, 3 * n + k1],   # hinten
                    np.c_[n + k, n + k1, 3 * n + k1], np.c_[n + k, 3 * n + k1, 3 * n + k]])  # Lochwand
    # Vorlage volle Zelle
    h = RASTER / 2
    vv = np.array([[-h, -h, zv], [h, -h, zv], [h, h, zv], [-h, h, zv],
                   [-h, -h, zh], [h, -h, zh], [h, h, zh], [-h, h, zh]], float)
    tv = np.array([[0, 1, 2], [0, 2, 3], [4, 6, 5], [4, 7, 6]])
    ii, jj = np.meshgrid(np.arange(spalten), np.arange(zeilen), indexing="ij")
    mitte = np.c_[RASTER / 2 + ii.ravel() * RASTER, RASTER / 2 + jj.ravel() * RASTER, np.zeros(ii.size)]
    loch = ((ii + jj) % 2 == muster).ravel()
    teile_v, teile_t, off = [], [], 0
    for vorlage_v, vorlage_t, auswahl in ((vl, tl, loch), (vv, tv, ~loch)):
        m = mitte[auswahl]
        if len(m) == 0:
            continue
        v = (vorlage_v[None, :, :] + m[:, None, :]).reshape(-1, 3)
        t = (vorlage_t[None, :, :] + (np.arange(len(m)) * len(vorlage_v))[:, None, None]).reshape(-1, 3) + off
        teile_v.append(v)
        teile_t.append(t)
        off += len(v)
    # Zusatzrand (vorn und hinten je ein Streifen links, rechts, unten, oben)
    B, H = spalten * RASTER, zeilen * RASTER
    r = rand
    if r > 0:
        for x0, y0, x1, y1 in ((-r, -r, 0, H + r), (B, -r, B + r, H + r), (0, -r, B, 0), (0, H, B, H + r)):
            teile_v.append(np.array([[x0, y0, zv], [x1, y0, zv], [x1, y1, zv], [x0, y1, zv],
                                     [x0, y0, zh], [x1, y0, zh], [x1, y1, zh], [x0, y1, zh]], float))
            teile_t.append(tv + off)
            off += 8
    # Randflächen
    rv = np.array([[-r, -r, zv], [B + r, -r, zv], [B + r, H + r, zv], [-r, H + r, zv],
                   [-r, -r, zh], [B + r, -r, zh], [B + r, H + r, zh], [-r, H + r, zh]], float)
    rt = np.array([[0, 4, 5], [0, 5, 1], [1, 5, 6], [1, 6, 2], [2, 6, 7], [2, 7, 3], [3, 7, 4], [3, 4, 0]]) + off
    teile_v.append(rv)
    teile_t.append(rt)
    off += len(rv)
    # Kappen der Wandbefestigung (Zylinder vor der Platte)
    kw = np.arange(24) * 2 * math.pi / 24
    kr = np.c_[np.cos(kw), np.sin(kw)] * KAPPE_D / 2
    k = np.arange(24)
    k1 = (k + 1) % 24
    kt = np.vstack([np.c_[np.full(24, 48), k, k1],                       # Deckfläche
                    np.c_[k, 24 + k, 24 + k1], np.c_[k, 24 + k1, k1]])   # Mantel
    for kx, ky in kappen:
        kv = np.vstack([np.c_[kr + (kx, ky), np.full(24, zv + KAPPE_H)], np.c_[kr + (kx, ky), np.full(24, zv)],
                        [[kx, ky, zv + KAPPE_H]]])
        teile_v.append(kv)
        teile_t.append(kt + off)
        off += len(kv)
    return np.vstack(teile_v), np.vstack(teile_t).astype(np.int64)


def platten_loecher(spalten, zeilen):
    """Menge der Lochmitten (gerundet) der Platte."""
    muster = platten_form(spalten, zeilen)[0]
    return {(round(RASTER / 2 + i * RASTER, 3), round(RASTER / 2 + j * RASTER, 3))
            for i in range(spalten) for j in range(zeilen) if (i + j) % 2 == muster}


def platte_cq(spalten, zeilen, dicke, kappen=()):
    """Lochplatte als CAD-Körper (nur für den STEP-Export, dauert bei großen Platten etwas)."""
    B, H = spalten * RASTER, zeilen * RASTER
    r = platten_form(spalten, zeilen)[1]
    platte = cq.Workplane("XY").box(B + 2 * r, H + 2 * r, dicke, centered=False).translate((-r, -r, -dicke))
    loecher = sorted(platten_loecher(spalten, zeilen))
    platte = platte.cut(cq.Workplane("XY").workplane(offset=-dicke - 1).pushPoints(loecher)
                        .slot2D(skadis.LOCH_L, skadis.LOCH_B, angle=90).extrude(dicke + 2))
    if kappen:
        platte = platte.union(cq.Workplane("XY").pushPoints(list(kappen)).circle(KAPPE_D / 2).extrude(KAPPE_H))
    return platte


# --------------------------------------------------------------------------------------
# Teile
# --------------------------------------------------------------------------------------
def basis_params(p):
    """Parameter eines Teils ohne Verschiebung (die ergibt sich aus der Lage auf der Platte)."""
    p = dict(p)
    p["versatz_x"] = p["versatz_y"] = 0.0
    p["kabel"] = list(p.get("kabel", []))
    if p["art"] not in skadis.ABZWEIGE:          # Abgänge gibt es nur bei Abzweigen: gleiche Teile, gleicher Schlüssel
        p["abgang_v"] = p["abgang_h"] = 0.0
    return p


def pschluessel(p):
    return json.dumps(p, sort_keys=True, ensure_ascii=True)


def grundriss(p):
    """Umriss des Teils (Rechtecke, Ecke links unten des Teils = 0,0) – ohne CAD."""
    try:
        if p["art"] in skadis.ABZWEIGE:
            lay = skadis.abzweig_layout(p["art"], p["richtung"], p["spalten"], p["hoehe"], p["abgang_v"], p["abgang_h"])
            x0, y0 = lay["bbox"][:2]
            return [(a - x0, b - y0, c - x0, d - y0) for a, b, c, d in lay["aussen"]]
        B, H = skadis.abmessungen(p["art"], p["spalten"], p["hoehe"], p["richtung"])
        return [(0.0, 0.0, B, H)]
    except skadis.ParameterFehler:
        return []


# Seiten nach einer Vierteldrehung im Uhrzeigersinn
_IM_UZS = {"oben": "rechts", "rechts": "unten", "unten": "links", "links": "oben"}
_GEGEN_UZS = {v: k for k, v in _IM_UZS.items()}


def gedreht(p, uzs=True):
    """Parameter des um 90° gedrehten Teils. Die Langlöcher der Platte stehen immer senkrecht, deshalb wird
    das Teil als gedrehte Variante neu erzeugt (senkrecht <-> waagerecht, Richtung der Abgänge gedreht).
    Breiten in Spalten und Längen in mm tauschen die Rollen; nicht durch 20 teilbare Längen werden auf
    ganze Spalten gerundet."""
    p = copy.deepcopy(p)
    art = p["art"]
    seite = _IM_UZS if uzs else _GEGEN_UZS
    rechtecke = grundriss(p)
    B = max((r[2] for r in rechtecke), default=0.0)
    H = max((r[3] for r in rechtecke), default=0.0)
    n, h = p["spalten"], p["hoehe"]
    p["spalten"] = max(1, int(round(h / RASTER)))
    p["hoehe"] = float(n * RASTER)
    if art == "kanal":
        p["richtung"] = "horizontal" if p["richtung"] == "vertikal" else "vertikal"
    elif art == "winkel":
        neu = {seite[s] for s in p["richtung"].split("_")}
        p["richtung"] = next(r for r in skadis.RICHTUNGEN["winkel"] if set(r.split("_")) == neu)
    elif art == "t_stueck":
        p["richtung"] = seite[p["richtung"]]
    p["abgang_v"], p["abgang_h"] = p.get("abgang_h", 0.0), p.get("abgang_v", 0.0)
    if p.get("platine"):                             # Platine dreht mit (Drehung zählt gegen den Uhrzeigersinn)
        pl = p["platine"]
        dx, dy = pl.get("dx", 0.0), pl.get("dy", 0.0)
        pl["dx"], pl["dy"] = (dy, -dx) if uzs else (-dy, dx)
        pl["drehung"] = (int(pl.get("drehung", 0)) + (270 if uzs else 90)) % 360
    kabel = []
    for spec in p.get("kabel", []):
        wand, kw, kh, pos = skadis.parse_kabel(spec)
        if pos is not None:
            waagerecht = wand in ("unten", "oben")          # Lage entlang x, sonst entlang y
            if uzs:      # (x, y) -> (y, B - x)
                pos = B - pos if waagerecht else pos
            else:        # (x, y) -> (H - y, x)
                pos = pos if waagerecht else H - pos
        kabel.append(f"{seite[wand]}:{kw:g}x{kh:g}" + ("" if pos is None else f"@{round(pos, 2):g}"))
    p["kabel"] = kabel
    return p


def teil_name(p, hx=0.0, hy=0.0):
    vx, vy = (v + 0.0 for v in gui.kanonischer_versatz(-hx, -hy))       # + 0.0: kein „-0“ im Namen
    return skadis.auto_name(p["art"], p["spalten"], p["hoehe"], p["tiefe"], p["richtung"], p["abgang_v"],
                            p["abgang_h"], vx, vy, p.get("angeschnitten", False), p.get("platine"))


def bauteil(p, hx, hy):
    """CAD-Körper einer Teil-Variante (Lochmuster im Teil um hx/hy verschoben, siehe skadis.loch_versatz)."""
    return skadis.bauteil(**{**p, "kabel": tuple(p["kabel"]), "versatz_x": -hx, "versatz_y": -hy})


def berechne(p, hx, hy):
    """Eine Teil-Variante: Netze (Unterteil, Deckel, Verbinder, Verriegelung), Langlöcher, Maße.
    Ergebnis wird auf der Festplatte zwischengespeichert."""
    schluessel = hashlib.sha1(f"{_CODE}|{pschluessel(p)}|{hx:.3f}|{hy:.3f}".encode()).hexdigest()
    pfad = os.path.join(CACHE, schluessel + ".npz")
    if os.path.exists(pfad):
        try:
            with np.load(pfad, allow_pickle=False) as z:
                d = {k: z[k] for k in z.files}
            return dict(netz_u=(d["vu"], d["tu"]), netz_d=(d["vd"], d["td"]), netz_v=(d["vv"], d["tv"]),
                        netz_a=(d["va"], d["ta"]), pts=[tuple(x) for x in d["pts"].tolist()],
                        dims=tuple(d["dims"].tolist()))
        except Exception:  # noqa: BLE001 – kaputte Cache-Datei: neu rechnen
            pass
    try:
        with skadis.CAD_LOCK:
            u, dk, pts, dims = bauteil(p, hx, hy)
            erg = dict(netz_u=gui.netz(u), netz_d=gui.netz(dk), netz_v=gui.netz(skadis.verbinder(pts, p["platte"])),
                       netz_a=gui.netz(skadis.abdeckung(pts, p["platte"])), pts=pts, dims=dims)
    except skadis.ParameterFehler as e:
        return dict(fehler=str(e))
    except Exception:  # noqa: BLE001
        return dict(fehler=T("Geometrie konnte nicht erzeugt werden:\n") + traceback.format_exc(limit=2))
    try:
        os.makedirs(CACHE, exist_ok=True)
        np.savez_compressed(pfad, vu=erg["netz_u"][0], tu=erg["netz_u"][1], vd=erg["netz_d"][0], td=erg["netz_d"][1],
                            vv=erg["netz_v"][0], tv=erg["netz_v"][1], va=erg["netz_a"][0], ta=erg["netz_a"][1],
                            pts=np.array(erg["pts"], float).reshape(-1, 2), dims=np.array(erg["dims"], float))
    except OSError:
        pass
    return erg


class Rechenknecht(QtCore.QThread):
    """Berechnet Teil-Varianten nacheinander im Hintergrund."""
    fertig = QtCore.Signal(object, object)

    def __init__(self):
        super().__init__()
        self.auftraege = queue.Queue()

    def auftrag(self, vkey, params, hx, hy):
        self.auftraege.put((vkey, params, hx, hy))

    def stoppen(self):
        self.auftraege.put(None)
        self.wait(30000)

    def run(self):
        while True:
            job = self.auftraege.get()
            if job is None:
                return
            vkey, p, hx, hy = job
            self.fertig.emit(vkey, berechne(p, hx, hy))


class Teil:
    def __init__(self, params, x=0.0, y=0.0, neu=True):
        self.params = params
        self.pkey = pschluessel(params)
        self.x, self.y = x, y
        self.neu = neu              # True: freien Platz suchen, sobald die Lochlage bekannt ist
        self.variante = None        # angezeigte Variante (pkey, hx, hy)
        self.soll = None            # benötigte Variante an der aktuellen Lage
        self.actors = []            # (actor, art) mit art in u, ue, d, de, v, ve, a, ae
        self.fehler = ""
        self.warnung = ""


def _mapper(v, t):
    """Flächen- und Kanten-Mapper eines Netzes (für alle gleichen Teile gemeinsam)."""
    pd = gui.polydata(v, t)
    normalen = vtkPolyDataNormals()
    normalen.SetInputData(pd)
    normalen.SetFeatureAngle(35)
    normalen.SplittingOn()
    normalen.ConsistencyOn()
    fl = vtkPolyDataMapper()
    fl.SetInputConnection(normalen.GetOutputPort())
    fe = vtkFeatureEdges()
    fe.SetInputData(pd)
    fe.BoundaryEdgesOff()
    fe.FeatureEdgesOn()
    fe.SetFeatureAngle(35)
    fe.ManifoldEdgesOff()
    fe.NonManifoldEdgesOff()
    ka = vtkPolyDataMapper()
    ka.SetInputConnection(fe.GetOutputPort())
    ka.ScalarVisibilityOff()
    return fl, ka


# --------------------------------------------------------------------------------------
# Maus: Teil anklicken und ziehen, sonst Kamera drehen
# --------------------------------------------------------------------------------------
class Stil(vtkInteractorStyleTrackballCamera):
    def __init__(self, fenster):
        super().__init__()
        self.f = fenster
        self.zieht = None
        self.AddObserver("LeftButtonPressEvent", self._runter)
        self.AddObserver("MouseMoveEvent", self._bewegt)
        self.AddObserver("LeftButtonReleaseEvent", self._hoch)
        self.AddObserver("CharEvent", lambda o, e: None)      # keine VTK-Tastenkürzel (e/q würden beenden)
        self.AddObserver("KeyPressEvent", lambda o, e: None)

    def _runter(self, obj, ev):
        x, y = self.GetInteractor().GetEventPosition()
        teil, punkt = self.f.teil_bei(x, y)
        if teil is None:
            self.OnLeftButtonDown()
            return
        self.f.waehlen(teil)
        p = self.f.auf_ebene(x, y, punkt[2])
        if p is None:
            return
        self.zieht = (teil, punkt[2], teil.x - p[0], teil.y - p[1])

    def _bewegt(self, obj, ev):
        if self.zieht is None:
            self.OnMouseMove()
            return
        teil, z, dx, dy = self.zieht
        x, y = self.GetInteractor().GetEventPosition()
        p = self.f.auf_ebene(x, y, z)
        if p is not None:
            self.f.ziehen(teil, p[0] + dx, p[1] + dy)

    def _hoch(self, obj, ev):
        if self.zieht is None:
            self.OnLeftButtonUp()
            return
        teil = self.zieht[0]
        self.zieht = None
        self.f.abgelegt(teil)


# --------------------------------------------------------------------------------------
# Fenster
# --------------------------------------------------------------------------------------
VARIANTEN = {}     # berechnete Teil-Varianten (Netze) – überdauern das Schließen des Fensters
BASIS = {}


class AnordnungsFenster(QtWidgets.QMainWindow):
    def __init__(self):
        super().__init__()
        self.editor = None          # Teil-Editor (skadis_gui.Hauptfenster), wird bei Bedarf geöffnet
        self.zeichner = None        # Fenster „Kanal zeichnen“
        self.settings = QtCore.QSettings("SkadisGenerator", "Anordnung")
        self.setWindowTitle(T("Skadis Kabelkanal & Gehäuse – Generator"))
        self.resize(1400, 900)
        self.teile = []
        self.gewaehlt = None
        self.varianten = VARIANTEN  # vkey -> Daten (oder {"fehler": ...}); bleibt über das Fenster hinaus erhalten
        self.basis = BASIS          # pkey -> (px, py) erstes Langloch der Standardlage
        self.angefragt = set()
        self.mapper = {}            # (vkey, art) -> (Flächen-Mapper, Kanten-Mapper)
        self.actor_teil = {}
        self.platte_actor = None
        self.kappen = []            # Mitten der Wandbefestigungs-Kappen (wenn eingeblendet)
        self.vr = None
        self.knecht = Rechenknecht()
        self.knecht.fertig.connect(self._variante_fertig)
        self.knecht.start()

        split = QtWidgets.QSplitter()
        split.addWidget(self._seitenleiste())
        split.addWidget(self._ansicht())
        split.setStretchFactor(1, 1)
        split.setCollapsible(0, False)
        self.split = split
        self.setCentralWidget(split)
        self.statusBar().showMessage(T("Teil anklicken und ziehen · Pfeiltasten verschieben · Entf entfernen · "
                                       "Strg+D duplizieren"))
        self._sprachmenue()
        self._platte_laden()
        self._platte_neu()
        letzte = self.settings.value("letzte")
        if letzte:
            try:
                self._aus_daten(json.loads(letzte))
            except Exception:  # noqa: BLE001
                pass

    # ---------------- Aufbau ----------------
    def _seitenleiste(self):
        w = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(w)

        g = QtWidgets.QGroupBox(T("Lochplatte"))
        f = QtWidgets.QFormLayout(g)
        self.groesse = QtWidgets.QComboBox()
        for text, *_ in PLATTEN:
            self.groesse.addItem(T(text))
        self.p_spalten = QtWidgets.QSpinBox()
        self.p_spalten.setRange(2, 400)
        self.p_spalten.setSuffix(" " + T("Spalten"))
        self.p_zeilen = QtWidgets.QSpinBox()
        self.p_zeilen.setRange(2, 400)
        self.p_zeilen.setSuffix(" " + T("Zeilen"))
        self.p_info = QtWidgets.QLabel()
        f.addRow(T("Größe:"), self.groesse)
        f.addRow(T("Breite:"), self.p_spalten)
        f.addRow(T("Höhe:"), self.p_zeilen)
        f.addRow("", self.p_info)
        self.befestigung = QtWidgets.QCheckBox(T("Wandbefestigung in den Ecklöchern"))
        self.befestigung.setToolTip(T("Zeigt die runden Kappen der IKEA-Wandbefestigung, die auf vier Lochpositionen "
                                      "nahe den Ecken sitzen.\nTeile, die darauf liegen, werden markiert. Nur bei "
                                      "den IKEA-Größen."))
        self.befestigung.setChecked(self.settings.value("befestigung", "false") == "true")
        f.addRow("", self.befestigung)
        lay.addWidget(g)

        g2 = QtWidgets.QGroupBox(T("Teile"))
        l2 = QtWidgets.QVBoxLayout(g2)
        neu_zeile = QtWidgets.QHBoxLayout()
        editor = QtWidgets.QPushButton(T("Teil einstellen …"))
        editor.setMinimumHeight(34)
        editor.setToolTip(T("Öffnet den Teil-Editor: Kanal, Abzweig oder Gehäuse genau einstellen, ansehen, als STEP "
                            "exportieren\nund mit „Zur Anordnung hinzufügen“ auf die Platte setzen."))
        editor.clicked.connect(self.editor_oeffnen)
        zeichnen = QtWidgets.QPushButton(T("Kanal zeichnen …"))
        zeichnen.setMinimumHeight(34)
        zeichnen.setToolTip(T("Öffnet ein Fenster mit der Lochplatte, auf der die Form eines Kabelkanals am Raster "
                              "zusammengeklickt wird.\nDaraus werden Kanäle, Winkel, T-Stücke und Kreuzungen."))
        zeichnen.clicked.connect(self.zeichner_oeffnen)
        neu_zeile.addWidget(editor)
        neu_zeile.addWidget(zeichnen)
        l2.addLayout(neu_zeile)
        self.liste = QtWidgets.QListWidget()
        self.liste.setWordWrap(True)
        self.liste.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        self.liste.setMinimumHeight(160)
        self.liste.currentRowChanged.connect(self._liste_gewaehlt)
        l2.addWidget(self.liste, 1)
        zeile = QtWidgets.QHBoxLayout()
        zeile.setSpacing(2)
        for pfeil, tt, dx, dy in ((QtCore.Qt.LeftArrow, "nach links", -1, 0), (QtCore.Qt.RightArrow, "nach rechts", 1, 0),
                                  (QtCore.Qt.UpArrow, "nach oben", 0, 1), (QtCore.Qt.DownArrow, "nach unten", 0, -1)):
            b = QtWidgets.QToolButton()
            b.setArrowType(pfeil)
            b.setToolTip(T(tt) + " " + T("(Pfeiltasten in der Ansicht)"))
            b.clicked.connect(lambda _=False, dx=dx, dy=dy: self.schieben(dx, dy))
            zeile.addWidget(b)
        self.schritt = QtWidgets.QComboBox()
        self.schritt.addItem(T("ganze Spalte/Zeile"), 20.0)
        self.schritt.addItem(T("halbe Spalte/Zeile"), 10.0)
        self.schritt.setToolTip(T("Einrasten beim Ziehen und Schrittweite der Pfeiltasten"))
        self.schritt.setCurrentIndex(1)                 # Standard: halbe Spalte/Zeile
        zeile.addSpacing(4)
        zeile.addWidget(self.schritt, 1)
        l2.addLayout(zeile)
        zeile2 = QtWidgets.QHBoxLayout()
        dup = QtWidgets.QPushButton(T("Duplizieren"))
        dup.clicked.connect(self.duplizieren)
        weg = QtWidgets.QPushButton(T("Entfernen"))
        weg.clicked.connect(self.entfernen)
        alle_weg = QtWidgets.QPushButton(T("Alle entfernen"))
        alle_weg.clicked.connect(self.alle_entfernen)
        for b in (dup, weg, alle_weg):
            zeile2.addWidget(b)
        l2.addLayout(zeile2)
        zeile3 = QtWidgets.QHBoxLayout()
        for text, tt, uzs in (("↻ 90° drehen", "Im Uhrzeigersinn drehen (Taste R in der Ansicht)", True),
                              ("↺ 90° drehen", "Gegen den Uhrzeigersinn drehen (Umschalt+R in der Ansicht)", False)):
            b = QtWidgets.QPushButton(T(text))
            b.setToolTip(T(tt) + "\n" + T("Das Teil wird als gedrehte Variante neu erzeugt (senkrecht ↔ waagerecht), "
                                          "damit seine Langlöcher weiter auf die Platte passen."))
            b.clicked.connect(lambda _=False, uzs=uzs: self.drehen(uzs))
            zeile3.addWidget(b)
        l2.addLayout(zeile3)
        self.teil_info = QtWidgets.QLabel()
        self.teil_info.setWordWrap(True)
        self.teil_info.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        l2.addWidget(self.teil_info)
        lay.addWidget(g2, 1)

        g3 = QtWidgets.QGroupBox(T("Ansicht"))
        f3 = QtWidgets.QVBoxLayout(g3)
        self.zeige_deckel = QtWidgets.QCheckBox(T("Deckel anzeigen"))
        self.zeige_deckel.setChecked(True)
        self.zeige_verbinder = QtWidgets.QCheckBox(T("Verbinder + Verriegelung anzeigen"))
        self.zeige_verbinder.setChecked(True)
        self.zeige_platte = QtWidgets.QCheckBox(T("Skadis-Lochplatte anzeigen"))
        self.zeige_platte.setChecked(True)
        for cb in (self.zeige_deckel, self.zeige_verbinder, self.zeige_platte):
            cb.toggled.connect(self._sichtbarkeit)
            f3.addWidget(cb)
        self.vr_knopf = QtWidgets.QPushButton(T("In VR-Brille ansehen"))
        self.vr_knopf.clicked.connect(self.vr_umschalten)
        f3.addWidget(self.vr_knopf)
        lay.addWidget(g3)

        g4 = QtWidgets.QGroupBox(T("Datei"))
        l4 = QtWidgets.QGridLayout(g4)
        knoepfe = [(T("Speichern …"), self.speichern), (T("Laden …"), self.laden),
                   (T("Stückliste …"), self.stueckliste), (T("Alle Teile als STEP …"), self.teile_exportieren),
                   (T("Anordnung als STEP …"), self.anordnung_exportieren)]
        for i, (text, fn) in enumerate(knoepfe):
            b = QtWidgets.QPushButton(text)
            b.clicked.connect(fn)
            l4.addWidget(b, i // 2, i % 2)
        self.step_platte = QtWidgets.QCheckBox(T("Anordnung mit Lochplatte (dauert länger)"))
        l4.addWidget(self.step_platte, 3, 0, 1, 2)
        lay.addWidget(g4)

        self.groesse.currentIndexChanged.connect(self._groesse_gewaehlt)
        self.p_spalten.valueChanged.connect(self._platte_neu)
        self.p_zeilen.valueChanged.connect(self._platte_neu)
        self.befestigung.toggled.connect(self._platte_neu)

        scroll = QtWidgets.QScrollArea()
        scroll.setWidget(w)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        self.links_scroll = scroll
        return scroll

    def _ansicht(self):
        w = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        leiste = QtWidgets.QHBoxLayout()
        for text, fn in [("Vorne (Wandansicht)", self.ansicht_vorne), ("Iso", self.ansicht_iso),
                         ("Rückseite", self.ansicht_hinten), ("Einpassen", self.einpassen)]:
            b = QtWidgets.QPushButton(T(text))
            b.clicked.connect(fn)
            leiste.addWidget(b)
        leiste.addStretch(1)
        hilfe = QtWidgets.QLabel(T("Teil ziehen: verschieben · sonst links ziehen: drehen · Mausrad: zoomen · "
                                   "Mitte/Shift+Links: verschieben der Ansicht · R: Teil drehen"))
        hilfe.setStyleSheet("color: gray")
        leiste.addWidget(hilfe)
        lay.addLayout(leiste)

        self.vtk = QVTKRenderWindowInteractor(w)
        self.vtk.setFocusPolicy(QtCore.Qt.StrongFocus)
        lay.addWidget(self.vtk, 1)
        self.ren = vtkRenderer()
        self.ren.GradientBackgroundOn()
        self.ren.SetBackground(0.16, 0.18, 0.22)
        self.ren.SetBackground2(0.36, 0.39, 0.45)
        self.vtk.GetRenderWindow().AddRenderer(self.ren)
        self.vtk.GetRenderWindow().SetMultiSamples(8)
        self.stil = Stil(self)
        self.vtk.GetRenderWindow().GetInteractor().SetInteractorStyle(self.stil)
        self.picker = vtkPropPicker()
        # Tasten nur, wenn die 3D-Ansicht den Fokus hat (Listen/Felder behalten ihre Pfeiltasten)
        for taste, fn in ((QtCore.Qt.Key_Left, lambda: self.schieben(-1, 0)), (QtCore.Qt.Key_Right, lambda: self.schieben(1, 0)),
                          (QtCore.Qt.Key_Up, lambda: self.schieben(0, 1)), (QtCore.Qt.Key_Down, lambda: self.schieben(0, -1)),
                          (QtCore.Qt.Key_Delete, self.entfernen), (QtCore.Qt.Key_Escape, lambda: self.waehlen(None)),
                          (QtCore.Qt.Key_R, lambda: self.drehen(True)),
                          (QtCore.Qt.SHIFT | QtCore.Qt.Key_R, lambda: self.drehen(False))):
            QtGui.QShortcut(QtGui.QKeySequence(taste), self.vtk, fn, context=QtCore.Qt.WidgetShortcut)
        QtGui.QShortcut(QtGui.QKeySequence("Ctrl+D"), self, self.duplizieren)
        self.warte = QtWidgets.QLabel(T("berechne …"), self.vtk)
        self.warte.setStyleSheet("background: rgba(0,0,0,150); color: white; padding: 6px 12px; border-radius: 4px;")
        self.warte.move(12, 12)
        self.warte.hide()
        return w

    def showEvent(self, e):
        super().showEvent(e)
        if not getattr(self, "_vtk_init", False):
            self.vtk.Initialize()
            self.vtk.Start()
            self._vtk_init = True
            QtCore.QTimer.singleShot(0, self._links_anpassen)
            QtCore.QTimer.singleShot(0, self.ansicht_vorne)

    def _links_anpassen(self):
        sc = self.links_scroll
        sc.widget().adjustSize()
        inhalt = max(sc.widget().minimumSizeHint().width(), sc.widget().sizeHint().width())
        breite = inhalt + sc.verticalScrollBar().sizeHint().width() + 2 * sc.frameWidth() + 4
        sc.setMinimumWidth(breite)
        groessen = self.split.sizes()
        if groessen[0] < breite:
            self.split.setSizes([breite, max(400, (sum(groessen) or self.width()) - breite)])

    # ---------------- Lochplatte ----------------
    def _platte_laden(self):
        sp = int(self.settings.value("spalten", 27))
        ze = int(self.settings.value("zeilen", 27))
        self._setze_platte(sp, ze)

    def _setze_platte(self, sp, ze):
        for w in (self.p_spalten, self.p_zeilen, self.groesse):
            w.blockSignals(True)
        self.p_spalten.setValue(sp)
        self.p_zeilen.setValue(ze)
        self.groesse.setCurrentIndex(self._groesse_index(sp, ze))
        for w in (self.p_spalten, self.p_zeilen, self.groesse):
            w.blockSignals(False)

    @staticmethod
    def _groesse_index(sp, ze):
        return next((i for i, (_, s, z, *_) in enumerate(PLATTEN) if (s, z) == (sp, ze)), len(PLATTEN) - 1)

    def _groesse_gewaehlt(self, *_):
        _, sp, ze, *_ = PLATTEN[self.groesse.currentIndex()]
        if sp:
            self._setze_platte(sp, ze)
            self._platte_neu()

    def _platte_neu(self, *_):
        sp, ze = self.p_spalten.value(), self.p_zeilen.value()
        self.groesse.blockSignals(True)
        self.groesse.setCurrentIndex(self._groesse_index(sp, ze))
        self.groesse.blockSignals(False)
        self.p_info.setText(T("{b} × {h} mm, {n} Löcher").format(
            b=i18n.zahl(f"{sp * RASTER + 2 * platten_form(sp, ze)[1]:g}"),
            h=i18n.zahl(f"{ze * RASTER + 2 * platten_form(sp, ze)[1]:g}"), n=len(platten_loecher(sp, ze))))
        if self.platte_actor is not None:
            self.ren.RemoveActor(self.platte_actor)
        self.befestigung.setEnabled((sp, ze) in BEFESTIGUNG)
        self.kappen = befestigung_mitten(sp, ze) if self.befestigung.isChecked() else []
        self.platten_daten = platten_netz(sp, ze, self.dicke(), -gui.PLATTE_ABSTAND, self.kappen)
        m = vtkPolyDataMapper()
        m.SetInputData(gui.polydata(*self.platten_daten))
        self.platte_actor = vtkActor()
        self.platte_actor.SetMapper(m)
        self.platte_actor.GetProperty().SetColor(*gui.FARBE_PLATTE)
        self.platte_actor.PickableOff()
        self.platte_actor.SetVisibility(self.zeige_platte.isChecked())
        self.ren.AddActor(self.platte_actor)
        self.loecher = platten_loecher(sp, ze)
        if self.zeichner is not None:             # Zeichenfläche an die neue Plattengröße anpassen
            self.zeichner.flaeche.groesse_neu()
            self.zeichner.neu_berechnen()
        self._pruefen()
        self._render()

    def dicke(self):
        return float(grund_params(self.editor)["platte"])

    # ---------------- Kamera ----------------
    def _kamera(self, richtung, oben):
        sp, ze = self.p_spalten.value(), self.p_zeilen.value()
        c = self.ren.GetActiveCamera()
        mitte = np.array([sp * RASTER / 2, ze * RASTER / 2, 0.0])
        c.SetFocalPoint(*mitte)
        c.SetPosition(*(mitte + np.array(richtung, dtype=float) * 3000))
        c.SetViewUp(*oben)
        self.ren.ResetCamera()
        c.Zoom(1.1)
        self._render()

    def ansicht_vorne(self):
        self._kamera((0, 0, 1), (0, 1, 0))

    def ansicht_iso(self):
        self._kamera((0.6, -0.5, 1.0), (0, 1, 0))

    def ansicht_hinten(self):
        self._kamera((0, 0, -1), (0, 1, 0))

    def einpassen(self):
        self.ren.ResetCamera()
        self._render()

    def _render(self):
        if getattr(self, "_vtk_init", False):
            self.ren.ResetCameraClippingRange()
            self.vtk.GetRenderWindow().Render()
        if self.zeichner is not None and self.zeichner.isVisible():
            self.zeichner.flaeche.update()        # graue Umrisse der vorhandenen Teile

    # ---------------- Teile verwalten ----------------
    def hinzufuegen(self, params):
        """Teil aus dem Teil-Editor auf einen freien Platz setzen."""
        self._teil_neu(Teil(basis_params(params)))
        self.statusBar().showMessage(T("Teil hinzugefügt – es wird berechnet und auf einen freien Platz gesetzt."), 8000)

    def aus_zeichnung(self, liste):
        """Teile aus dem Zeichenfenster: [(Teilparameter, Mitte in mm)] – Mitte wird auf halbe Felder eingerastet."""
        grund = grund_params(self.editor)
        for p, mitte in liste:
            t = Teil(basis_params({**grund, **p}), neu=False)
            t.ziel, t.ziel_schritt = mitte, RASTER / 2
            self.teile.append(t)
            self._variante_pruefen(t)
        self._liste_neu()
        if self.teile:
            self.waehlen(self.teile[-1])
        self.statusBar().showMessage(T("{n} Teile aus der Zeichnung übernommen.").format(n=len(liste)), 8000)

    # ---------------- weitere Fenster ----------------
    def editor_oeffnen(self):
        if self.editor is None:
            self.editor = gui.Hauptfenster(self)
        self.editor.show()
        self.editor.raise_()
        self.editor.activateWindow()

    def zeichner_oeffnen(self):
        if self.zeichner is None:
            import kanal_zeichnen
            self.zeichner = kanal_zeichnen.ZeichenFenster(self)
        self.zeichner.show()
        self.zeichner.raise_()
        self.zeichner.activateWindow()

    def _sprachmenue(self):
        menue = self.menuBar().addMenu(T("Sprache / Language"))
        gruppe = QtGui.QActionGroup(self)
        aktuell = QtCore.QSettings("SkadisGenerator", "GUI").value("sprache", "auto")
        for code, text in (("auto", T("Automatisch (Windows-Sprache)")), ("de", "Deutsch"), ("en", "English")):
            a = menue.addAction(text)
            a.setCheckable(True)
            a.setChecked(code == aktuell)
            a.triggered.connect(lambda _=False, c=code: self._sprache_waehlen(c))
            gruppe.addAction(a)

    def _sprache_waehlen(self, code):
        QtCore.QSettings("SkadisGenerator", "GUI").setValue("sprache", code)
        neu = i18n.system_language() if code == "auto" else code
        if neu == i18n.LANG:
            return
        frage = QtWidgets.QMessageBox.question(
            self, "Sprache / Language", T("Die Sprache wird nach einem Neustart übernommen. Jetzt neu starten?"))
        if frage == QtWidgets.QMessageBox.Yes:
            self.close()
            QtCore.QProcess.startDetached(sys.executable, [os.path.abspath(gui.__file__)])

    def _teil_neu(self, teil):
        self.teile.append(teil)
        self._variante_pruefen(teil)
        self._liste_neu()
        self.waehlen(teil)

    def duplizieren(self):
        t = self.gewaehlt
        if t is None:
            return
        neu = Teil(copy.deepcopy(t.params), t.x, t.y, neu=True)
        neu.vorbild = t
        self._teil_neu(neu)

    def drehen(self, uzs=True):
        """Gewähltes Teil um 90° drehen; die Mitte bleibt (eingerastet) an ihrem Platz."""
        t = self.gewaehlt
        if t is None or t.variante is None:
            return
        rechtecke = grundriss(t.params)
        if not rechtecke:
            return
        mitte = (t.x + max(r[2] for r in rechtecke) / 2, t.y + max(r[3] for r in rechtecke) / 2)
        dm = getattr(t, "dreh_mitte", None)
        if dm is not None and dm[1] == (t.x, t.y):     # seit der letzten Drehung nicht verschoben:
            mitte = dm[0]                              # gleiche Mitte, damit Zurückdrehen nicht wandert
        t.vorher = (t.params, t.x, t.y)                 # falls die gedrehte Form nicht erzeugt werden kann
        t.params = gedreht(t.params, uzs)
        t.pkey = pschluessel(t.params)
        t.ziel = mitte
        t.variante = t.soll = None
        t.fehler = t.warnung = ""
        for a, _ in t.actors:                           # alte Form halb durchsichtig, bis die neue fertig ist
            a.GetProperty().SetOpacity(0.35)
        self._variante_pruefen(t)
        self._pruefen()
        self._liste_neu()
        self._info()
        self._render()

    def entfernen(self):
        t = self.gewaehlt
        if t is None:
            return
        self._actors_weg(t)
        self.teile.remove(t)
        self.gewaehlt = None
        self._pruefen()
        self._liste_neu()
        self.waehlen(self.teile[-1] if self.teile else None)
        self._render()

    def alle_entfernen(self):
        if self.teile and QtWidgets.QMessageBox.question(self, T("Alle entfernen"), T("Alle Teile von der Platte "
                                                                                      "entfernen?")) != QtWidgets.QMessageBox.Yes:
            return
        for t in self.teile:
            self._actors_weg(t)
        self.teile = []
        self.gewaehlt = None
        self._liste_neu()
        self.waehlen(None)
        self._render()

    def _actors_weg(self, t):
        for a, _ in t.actors:
            self.ren.RemoveActor(a)
            self.actor_teil.pop(a, None)
        t.actors = []

    # ---------------- Lage / Einrasten ----------------
    def _ursprung(self, teil):
        """Eine Lage (x, y) der Standard-Variante, bei der ihre Langlöcher auf Plattenlöcher treffen."""
        px, py = self.basis[teil.pkey]
        muster = platten_form(self.p_spalten.value(), self.p_zeilen.value())[0]    # Feld links unten ohne Loch:
        return RASTER / 2 + muster * RASTER - px, RASTER / 2 - py                 # erstes Loch eine Spalte weiter

    def einrasten(self, teil, x, y, s=None):
        if teil.pkey not in self.basis:
            return x, y
        s = s or self.schritt.currentData()
        x0, y0 = self._ursprung(teil)
        return x0 + round((x - x0) / s) * s, y0 + round((y - y0) / s) * s

    def _soll_variante(self, teil):
        x0, y0 = self._ursprung(teil)
        hx, hy = skadis.loch_versatz(teil.x - x0, teil.y - y0)
        return teil.pkey, round(hx, 3), round(hy, 3)

    def ziehen(self, teil, x, y):
        teil.x, teil.y = self.einrasten(teil, x, y)
        self._lage_setzen(teil)
        self._render()

    def abgelegt(self, teil):
        self._variante_pruefen(teil)
        self._pruefen()
        self._liste_neu()
        self._info()
        self._render()

    def schieben(self, dx, dy):
        t = self.gewaehlt
        if t is None:
            return
        s = self.schritt.currentData()
        t.x, t.y = self.einrasten(t, t.x + dx * s, t.y + dy * s)
        self._lage_setzen(t)
        self.abgelegt(t)

    def _lage_setzen(self, teil):
        for a, _ in teil.actors:
            a.SetPosition(teil.x, teil.y, 0.0)

    def _variante_pruefen(self, teil):
        """Benötigte Variante bestimmen und anzeigen bzw. berechnen lassen."""
        if teil.pkey not in self.basis:
            self._anfordern((teil.pkey, 0.0, 0.0), teil.params)
            return
        if teil.neu:
            teil.neu = False
            self._platz_suchen(teil)
        ziel = getattr(teil, "ziel", None)
        if ziel is not None:                          # gedrehtes Teil: Mitte bleibt, wo sie war
            teil.ziel = None
            rechtecke = grundriss(teil.params)
            B = max((r[2] for r in rechtecke), default=0.0)
            H = max((r[3] for r in rechtecke), default=0.0)
            teil.x, teil.y = self.einrasten(teil, ziel[0] - B / 2, ziel[1] - H / 2, getattr(teil, "ziel_schritt", None))
            teil.ziel_schritt = None
            teil.dreh_mitte = (ziel, (teil.x, teil.y))
            self._lage_setzen(teil)
        teil.soll = self._soll_variante(teil)
        if teil.soll == teil.variante:
            return
        if teil.soll in self.varianten:
            self._actors_bauen(teil)
        else:
            self._anfordern(teil.soll, teil.params)
            for a, _ in teil.actors:              # alte Form halb durchsichtig, bis die neue fertig ist
                a.GetProperty().SetOpacity(0.35)

    def _anfordern(self, vkey, params):
        if vkey in self.angefragt or vkey in self.varianten:
            return
        self.angefragt.add(vkey)
        self.knecht.auftrag(vkey, params, vkey[1], vkey[2])
        self.warte.show()
        self.warte.adjustSize()

    def _variante_fertig(self, vkey, daten):
        self.angefragt.discard(vkey)
        self.varianten[vkey] = daten
        pkey = vkey[0]
        if vkey[1:] == (0.0, 0.0):
            if "fehler" in daten:
                weg = [t for t in self.teile if t.pkey == pkey and t.variante is None]
                for t in weg:
                    if getattr(t, "vorher", None) is not None:      # gedreht: alte Form behalten
                        t.params, t.x, t.y = t.vorher
                        t.pkey, t.ziel, t.vorher = pschluessel(t.params), None, None
                        self._variante_pruefen(t)
                        continue
                    self._actors_weg(t)
                    self.teile.remove(t)
                    if self.gewaehlt is t:
                        self.gewaehlt = None
                if weg:
                    QtWidgets.QMessageBox.warning(self, T("Teil kann nicht erzeugt werden"), daten["fehler"])
            else:
                self.basis[pkey] = daten["pts"][0]
        for t in self.teile:
            if t.pkey == pkey:
                self._variante_pruefen(t)
        if not self.angefragt:
            self.warte.hide()
        self._pruefen()
        self._liste_neu()
        self._info()
        self._render()

    def _actors_bauen(self, teil):
        daten = self.varianten[teil.soll]
        if "fehler" in daten:
            # an dieser Stelle kein Verbinder möglich: bisherige (sonst Standard-)Form rot zeigen
            if not teil.actors:
                self._actors_aus(teil, (teil.pkey, 0.0, 0.0))
            teil.fehler = daten["fehler"].splitlines()[0]
            self._farben(teil)
            return
        teil.fehler = ""
        self._actors_aus(teil, teil.soll)

    def _actors_aus(self, teil, vkey):
        daten = self.varianten[vkey]
        self._actors_weg(teil)
        for art, key in (("u", "netz_u"), ("d", "netz_d"), ("v", "netz_v"), ("a", "netz_a")):
            mk = (vkey, art)
            if mk not in self.mapper:
                self.mapper[mk] = _mapper(*daten[key])
            fl, ka = self.mapper[mk]
            for m, typ in ((fl, art), (ka, art + "e")):
                a = vtkActor()
                a.SetMapper(m)
                if typ == art:
                    a.GetProperty().SetSpecular(0.25)
                    a.GetProperty().SetSpecularPower(25)
                else:
                    a.GetProperty().SetLineWidth(1.2)
                teil.actors.append((a, typ))
                self.actor_teil[a] = teil
                self.ren.AddActor(a)
        teil.variante = vkey
        self._lage_setzen(teil)
        self._farben(teil)
        self._sichtbarkeit()

    def _farben(self, teil):
        gewaehlt = teil is self.gewaehlt
        rot = bool(teil.fehler or teil.warnung)
        farben = {"u": FARBE_FEHLER if rot else (FARBE_WAHL if gewaehlt else gui.FARBE_UNTERTEIL),
                  "d": FARBE_FEHLER if rot else (DECKEL_WAHL if gewaehlt else gui.FARBE_DECKEL),
                  "v": gui.FARBE_VERBINDER, "a": gui.FARBE_ABDECKUNG}
        for a, typ in teil.actors:
            p = a.GetProperty()
            if typ.endswith("e"):
                p.SetColor(*(KANTE_WAHL if gewaehlt and typ in ("ue", "de") else (0.12, 0.12, 0.14)))
                p.SetLineWidth(2.5 if gewaehlt and typ in ("ue", "de") else 1.2)
            else:
                p.SetColor(*farben[typ])
            p.SetOpacity(1.0)

    def _sichtbarkeit(self, *_):
        if self.platte_actor is not None:
            self.platte_actor.SetVisibility(self.zeige_platte.isChecked())
        for t in self.teile:
            for a, typ in t.actors:
                if typ[0] == "d":
                    a.SetVisibility(self.zeige_deckel.isChecked())
                elif typ[0] in ("v", "a"):
                    a.SetVisibility(self.zeige_verbinder.isChecked())
        self._render()

    def _platz_suchen(self, teil):
        """Neues Teil: freie Stelle auf der Platte (zuerst neben dem Vorbild, sonst von oben links)."""
        rechtecke = grundriss(teil.params)
        if not rechtecke:
            return
        B = max(r[2] for r in rechtecke)
        H = max(r[3] for r in rechtecke)
        x0, y0 = self._ursprung(teil)
        W, Hp = self.p_spalten.value() * RASTER, self.p_zeilen.value() * RASTER
        kand = []
        vorbild = getattr(teil, "vorbild", None)
        if vorbild is not None:
            kand += [(vorbild.x + B + 1, vorbild.y), (vorbild.x, vorbild.y - H - 1), (vorbild.x - B - 1, vorbild.y),
                     (vorbild.x, vorbild.y + H + 1)]
        y = Hp - H
        while y >= -1e-6:
            x = 0.0
            while x + B <= W + 1e-6:
                kand.append((x, y))
                x += RASTER
            y -= RASTER
        for x, y in kand:
            # auf das Raster der Standardlage, aber ganz auf der Platte
            ex = x0 + math.ceil((x - x0) / RASTER - 1e-9) * RASTER
            ey = y0 + math.floor((y - y0) / RASTER + 1e-9) * RASTER
            if ex < -1e-6 or ey < -1e-6 or ex + B > W + 1e-6 or ey + H > Hp + 1e-6:
                continue
            if not any(self._ueberlappen(rechtecke, ex, ey, o) for o in self.teile if o is not teil and not o.neu):
                teil.x, teil.y = ex, ey
                return
        teil.x, teil.y = self.einrasten(teil, W / 2 - B / 2, Hp / 2 - H / 2)

    @staticmethod
    def _ueberlappen(rechtecke, x, y, anderes):
        for a in rechtecke:
            for b in grundriss(anderes.params):
                if (min(a[2] + x, b[2] + anderes.x) - max(a[0] + x, b[0] + anderes.x) > 0.05 and
                        min(a[3] + y, b[3] + anderes.y) - max(a[1] + y, b[1] + anderes.y) > 0.05):
                    return True
        return False

    def _pruefen(self):
        """Überlappungen, Überstand über die Platte und Verbinder ohne Plattenloch markieren."""
        W, Hp = self.p_spalten.value() * RASTER, self.p_zeilen.value() * RASTER
        fertige = [t for t in self.teile if t.variante is not None]
        for t in fertige:
            meldungen = []
            rechtecke = grundriss(t.params)
            # Wandüberstand über das Raster darf über die Plattenkante ragen, ebenso der Zusatzrand der Platte
            rand = skadis.ueberstand() + 0.05 + platten_form(self.p_spalten.value(), self.p_zeilen.value())[1]
            if any(r[0] + t.x < -rand or r[1] + t.y < -rand or r[2] + t.x > W + rand or r[3] + t.y > Hp + rand
                   for r in rechtecke):
                meldungen.append(T("ragt über die Lochplatte"))
            andere = [i + 1 for i, o in enumerate(self.teile) if o is not t and o.variante is not None
                      and self._ueberlappen(rechtecke, t.x, t.y, o)]
            if andere:
                meldungen.append(T("überlappt mit Teil {n}").format(n=", ".join(map(str, andere))))
            pts = self.varianten[t.variante].get("pts", [])
            ohne = sum((round(px + t.x, 3), round(py + t.y, 3)) not in self.loecher for px, py in pts)
            if ohne:
                meldungen.append(T("{n} Verbinder ohne Loch in der Platte").format(n=ohne))
            if auf_kappe(rechtecke, t.x, t.y, self.kappen):
                meldungen.append(T("liegt auf einer Wandbefestigung"))
            t.warnung = "; ".join(meldungen)
            self._farben(t)

    # ---------------- Auswahl / Liste ----------------
    def teil_bei(self, x, y):
        if not self.picker.Pick(x, y, 0, self.ren):
            return None, None
        return self.actor_teil.get(self.picker.GetActor()), self.picker.GetPickPosition()

    def auf_ebene(self, x, y, z):
        """Schnittpunkt des Sichtstrahls durch den Bildpunkt (x, y) mit der Ebene Z = z."""
        r = self.ren
        r.SetDisplayPoint(x, y, 0.0)
        r.DisplayToWorld()
        a = np.array(r.GetWorldPoint())
        r.SetDisplayPoint(x, y, 1.0)
        r.DisplayToWorld()
        b = np.array(r.GetWorldPoint())
        a, b = a[:3] / a[3], b[:3] / b[3]
        d = b - a
        if abs(d[2]) < 1e-9:
            return None
        return a + (z - a[2]) / d[2] * d

    def waehlen(self, teil):
        alt = self.gewaehlt
        self.gewaehlt = teil
        for t in (alt, teil):
            if t is not None and t in self.teile:
                self._farben(t)
        self.liste.blockSignals(True)
        self.liste.setCurrentRow(self.teile.index(teil) if teil in self.teile else -1)
        self.liste.blockSignals(False)
        self._info()
        self._render()

    def _liste_gewaehlt(self, zeile):
        if 0 <= zeile < len(self.teile):
            self.waehlen(self.teile[zeile])

    def _lage_text(self, t):
        """Rasterfeld der linken oberen Ecke, gezählt ab 1 von oben links, auf halbe Felder gerundet
        (Wandüberstände von 1–2 mm zählen nicht)."""
        rechtecke = grundriss(t.params)
        oben = t.y + (max(r[3] for r in rechtecke) if rechtecke else 0.0)
        sp = round(t.x / (RASTER / 2)) / 2 + 1
        ze = round((self.p_zeilen.value() * RASTER - oben) / (RASTER / 2)) / 2 + 1
        return T("Spalte {x}, Zeile {y}").format(x=self._zahl(sp), y=self._zahl(ze))

    @staticmethod
    def _zahl(v):
        return ("−" if v < -1e-9 else "") + gui.raster_bruch(v * RASTER)

    def _liste_neu(self):
        self.liste.blockSignals(True)
        self.liste.clear()
        for i, t in enumerate(self.teile):
            p = t.params
            text = f"{i + 1}. {T(gui.ART_NAME.get(p['art'], p['art']))} – "
            text += T("wird berechnet …") if t.variante is None else self._lage_text(t)
            text += "\n     " + teil_name(p)
            item = QtWidgets.QListWidgetItem(("⚠ " if (t.fehler or t.warnung) else "") + text)
            if t.fehler or t.warnung:
                item.setForeground(QtGui.QColor(230, 90, 80))
                item.setToolTip(t.fehler or t.warnung)
            self.liste.addItem(item)
        self.liste.setCurrentRow(self.teile.index(self.gewaehlt) if self.gewaehlt in self.teile else -1)
        self.liste.blockSignals(False)

    def _info(self):
        t = self.gewaehlt
        if t is None:
            self.teil_info.setText(T("Kein Teil gewählt.") if self.teile else
                                   T("Noch keine Teile – „Teil einstellen …“ öffnet den Teil-Editor, "
                                     "„Kanal zeichnen …“ das Zeichenfenster."))
            return
        zeilen = [f"<b>{T(gui.ART_NAME.get(t.params['art'], t.params['art']))}</b> – {teil_name(t.params)}"]
        if t.variante is not None:
            zeilen.append(self._lage_text(t) + " " + T("(gezählt von oben links)"))
            hx, hy = t.variante[1:]
            text = gui.lage_beschreibung(*gui.kanonischer_versatz(-hx, -hy))
            zeilen.append(T("Lochlage: ") + (text or T("Standardlage")))
            d = self.varianten[t.variante]
            zeilen.append(T("{n} Verbinder").format(n=len(d.get("pts", []))))
        if t.fehler:
            zeilen.append(f"<span style='color:#e65a50'>⚠ {t.fehler}</span>")
        if t.warnung:
            zeilen.append(f"<span style='color:#e65a50'>⚠ {t.warnung}</span>")
        self.teil_info.setText("<br>".join(zeilen))

    # ---------------- Speichern / Laden ----------------
    def _daten(self):
        return dict(format="skadis-anordnung", version=1,
                    platte=dict(spalten=self.p_spalten.value(), zeilen=self.p_zeilen.value()),
                    teile=[dict(params=t.params, x=round(t.x, 4), y=round(t.y, 4)) for t in self.teile])

    def _aus_daten(self, d):
        if d.get("format") != "skadis-anordnung":
            raise ValueError(T("Keine Skadis-Anordnung"))
        for t in self.teile:
            self._actors_weg(t)
        self.teile = []
        self.gewaehlt = None
        pl = d.get("platte", {})
        self._setze_platte(int(pl.get("spalten", 28)), int(pl.get("zeilen", 28)))
        self._platte_neu()
        for e in d.get("teile", []):
            t = Teil(basis_params(e["params"]), float(e["x"]), float(e["y"]), neu=False)
            self.teile.append(t)
            self._variante_pruefen(t)
        self._liste_neu()
        self._info()

    def speichern(self):
        pfad, _ = QtWidgets.QFileDialog.getSaveFileName(self, T("Anordnung speichern"), self._ordner("anordnung.json"),
                                                        T("Skadis-Anordnung (*.json)"))
        if not pfad:
            return
        with open(pfad, "w", encoding="utf-8") as f:
            json.dump(self._daten(), f, ensure_ascii=False, indent=1)
        self.settings.setValue("ordner", os.path.dirname(pfad))
        self.statusBar().showMessage(T("Gespeichert: ") + pfad, 10000)

    def laden(self):
        pfad, _ = QtWidgets.QFileDialog.getOpenFileName(self, T("Anordnung laden"), self._ordner(""),
                                                        T("Skadis-Anordnung (*.json)"))
        if not pfad:
            return
        try:
            with open(pfad, encoding="utf-8") as f:
                self._aus_daten(json.load(f))
        except Exception as e:  # noqa: BLE001
            QtWidgets.QMessageBox.warning(self, T("Fehler"), str(e))
            return
        self.settings.setValue("ordner", os.path.dirname(pfad))
        self.ansicht_vorne()

    def _ordner(self, datei):
        ordner = self.settings.value("ordner") or (self.editor.ordner.text() if self.editor is not None else
                                                   QtCore.QSettings("SkadisGenerator", "GUI").value("ordner", ""))
        return os.path.join(ordner, datei) if ordner else datei

    # ---------------- Stückliste / Export ----------------
    def _gruppen(self):
        """Gleiche Teile (gleiche Variante) zusammengefasst: [(vkey, params, Anzahl, Daten)]."""
        gruppen = {}
        for t in self.teile:
            if t.fehler or t.variante is None or "fehler" in self.varianten.get(t.variante, {"fehler": 1}):
                continue
            g = gruppen.setdefault(t.variante, [t.params, 0])
            g[1] += 1
        return [(k, p, n, self.varianten[k]) for k, (p, n) in gruppen.items()]

    def _bereit(self):
        if self.angefragt:
            QtWidgets.QMessageBox.information(self, T("Skadis-Anordnung"), T("Es werden noch Teile berechnet – "
                                                                             "bitte kurz warten."))
            return False
        if not self.teile:
            QtWidgets.QMessageBox.information(self, T("Skadis-Anordnung"), T("Noch keine Teile auf der Platte."))
            return False
        return True

    def stueckliste(self):
        if not self._bereit():
            return
        gruppen = self._gruppen()
        dlg = QtWidgets.QDialog(self)
        dlg.setWindowTitle(T("Stückliste"))
        dlg.resize(900, 420)
        lay = QtWidgets.QVBoxLayout(dlg)
        tab = QtWidgets.QTableWidget(len(gruppen), 5)
        tab.setHorizontalHeaderLabels([T("Anzahl"), T("Art"), T("Teil (Dateiname)"), T("Maße (mm)"),
                                       T("Verbinder je Teil")])
        zeilen = []
        for i, (k, p, n, d) in enumerate(gruppen):
            B, H, Ti = d["dims"]
            werte = [str(n), T(gui.ART_NAME.get(p["art"], p["art"])), teil_name(p, *k[1:]),
                     i18n.zahl(f"{B:.1f} × {H:.1f} × {Ti + skadis.DECKEL:.1f}"), str(len(d["pts"]))]
            zeilen.append(werte)
            for j, w in enumerate(werte):
                tab.setItem(i, j, QtWidgets.QTableWidgetItem(w))
        tab.resizeColumnsToContents()
        tab.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        lay.addWidget(tab)
        n_teile = sum(g[2] for g in gruppen)
        n_verb = sum(g[2] * len(g[3]["pts"]) for g in gruppen)
        summe = T("Summe: {t} Teile ({v} verschiedene), {n} Verbinder + {n} Verriegelungen").format(
            t=n_teile, v=len(gruppen), n=n_verb)
        lay.addWidget(QtWidgets.QLabel(summe))
        knoepfe = QtWidgets.QHBoxLayout()
        csv_k = QtWidgets.QPushButton(T("Als CSV speichern …"))
        step_k = QtWidgets.QPushButton(T("Alle Teile als STEP …"))
        zu = QtWidgets.QPushButton(T("Schließen"))
        knoepfe.addWidget(csv_k)
        knoepfe.addWidget(step_k)
        knoepfe.addStretch(1)
        knoepfe.addWidget(zu)
        lay.addLayout(knoepfe)
        zu.clicked.connect(dlg.accept)
        step_k.clicked.connect(lambda: (dlg.accept(), self.teile_exportieren()))

        def als_csv():
            pfad, _ = QtWidgets.QFileDialog.getSaveFileName(dlg, T("Stückliste speichern"),
                                                            self._ordner("stueckliste.csv"), "CSV (*.csv)")
            if not pfad:
                return
            with open(pfad, "w", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f, delimiter=";")
                w.writerow([T("Anzahl"), T("Art"), T("Teil (Dateiname)"), T("Maße (mm)"), T("Verbinder je Teil")])
                w.writerows(zeilen)
                w.writerow([])
                w.writerow([summe])
            self.statusBar().showMessage(T("Gespeichert: ") + pfad, 10000)
        csv_k.clicked.connect(als_csv)
        dlg.exec()

    def teile_exportieren(self):
        if not self._bereit():
            return
        ordner = QtWidgets.QFileDialog.getExistingDirectory(self, T("Ausgabeordner"), self._ordner(""))
        if not ordner:
            return
        self.settings.setValue("ordner", ordner)
        gruppen = self._gruppen()
        fortschritt = QtWidgets.QProgressDialog(T("Exportiere Teile …"), T("Abbrechen"), 0, len(gruppen) + 1, self)
        fortschritt.setWindowModality(QtCore.Qt.WindowModal)
        fortschritt.setMinimumDuration(0)
        dateien = []
        try:
            for i, (k, p, n, d) in enumerate(gruppen):
                fortschritt.setValue(i)
                QtWidgets.QApplication.processEvents()
                if fortschritt.wasCanceled():
                    break
                with skadis.CAD_LOCK:
                    u, dk, pts, dims = bauteil(p, k[1], k[2])
                    dateien += skadis.export(u, dk, teil_name(p, *k[1:]), ordner, dims)
            if not fortschritt.wasCanceled():
                with skadis.CAD_LOCK:
                    dateien += skadis.export_verbinder(ordner)
        except Exception as e:  # noqa: BLE001
            fortschritt.close()
            QtWidgets.QMessageBox.critical(self, T("Export fehlgeschlagen"), str(e))
            return
        fortschritt.setValue(len(gruppen) + 1)
        self._export_fertig(ordner, dateien)

    def anordnung_exportieren(self):
        if not self._bereit():
            return
        pfad, _ = QtWidgets.QFileDialog.getSaveFileName(self, T("Anordnung als STEP"),
                                                        self._ordner("anordnung.step"), "STEP (*.step)")
        if not pfad:
            return
        self.settings.setValue("ordner", os.path.dirname(pfad))
        fortschritt = QtWidgets.QProgressDialog(T("Exportiere Anordnung …"), T("Abbrechen"), 0, len(self.teile) + 2, self)
        fortschritt.setWindowModality(QtCore.Qt.WindowModal)
        fortschritt.setMinimumDuration(0)
        try:
            with skadis.CAD_LOCK:
                asm = cq.Assembly(name="Skadis_Anordnung")
                koerper = {}
                for i, t in enumerate(self.teile):
                    fortschritt.setValue(i)
                    QtWidgets.QApplication.processEvents()
                    if fortschritt.wasCanceled():
                        return
                    if t.fehler or t.variante is None or "fehler" in self.varianten[t.variante]:
                        continue
                    if t.variante not in koerper:
                        p, (_, hx, hy) = t.params, t.variante
                        u, dk, pts, _ = bauteil(p, hx, hy)
                        koerper[t.variante] = (u, dk, skadis.verbinder(pts, p["platte"]), skadis.abdeckung(pts, p["platte"]))
                    u, dk, v, a = koerper[t.variante]
                    loc = cq.Location(cq.Vector(t.x, t.y, 0))
                    asm.add(u, name=f"Teil_{i + 1}_Unterteil", loc=loc, color=cq.Color(0.3, 0.55, 0.85))
                    asm.add(dk, name=f"Teil_{i + 1}_Deckel", loc=loc, color=cq.Color(0.92, 0.62, 0.25))
                    if v is not None:
                        asm.add(v, name=f"Teil_{i + 1}_Verbinder", loc=loc, color=cq.Color(0.25, 0.25, 0.28))
                        asm.add(a, name=f"Teil_{i + 1}_Verriegelung", loc=loc, color=cq.Color(0.85, 0.85, 0.85))
                if self.step_platte.isChecked():
                    fortschritt.setLabelText(T("Lochplatte wird erzeugt …"))
                    fortschritt.setValue(len(self.teile))
                    QtWidgets.QApplication.processEvents()
                    asm.add(platte_cq(self.p_spalten.value(), self.p_zeilen.value(), self.dicke(), self.kappen),
                            name="Lochplatte",
                            color=cq.Color(0.93, 0.91, 0.86))
                fortschritt.setLabelText(T("Speichere STEP …"))
                fortschritt.setValue(len(self.teile) + 1)
                QtWidgets.QApplication.processEvents()
                asm.export(pfad)
        except Exception as e:  # noqa: BLE001
            fortschritt.close()
            QtWidgets.QMessageBox.critical(self, T("Export fehlgeschlagen"), str(e))
            return
        fortschritt.setValue(len(self.teile) + 2)
        self._export_fertig(os.path.dirname(pfad), [pfad])

    def _export_fertig(self, ordner, dateien):
        self.statusBar().showMessage(T("Exportiert: ") + ", ".join(os.path.basename(x) for x in dateien), 15000)
        box = QtWidgets.QMessageBox(self)
        box.setWindowTitle(T("Export fertig"))
        box.setText(T("Gespeichert:\n") + "\n".join(dateien[:30]) + ("\n…" if len(dateien) > 30 else ""))
        oeffnen = box.addButton(T("Ordner öffnen"), QtWidgets.QMessageBox.ActionRole)
        box.addButton(QtWidgets.QMessageBox.Ok)
        box.exec()
        if box.clickedButton() == oeffnen:
            os.startfile(os.path.abspath(ordner))

    # ---------------- VR ----------------
    def vr_umschalten(self):
        if self.vr is not None and self.vr.state() != QtCore.QProcess.NotRunning:
            self._vr_beenden()
            return
        if not self._bereit():
            return
        teile = [t for t in self.teile if not t.fehler and t.variante is not None
                 and "fehler" not in self.varianten[t.variante]]
        if not teile:
            return
        netze = {"unterteil": [], "deckel": [], "abdeckung": []}
        pts = []
        for t in teile:
            d = self.varianten[t.variante]
            off = np.array([t.x, t.y, 0.0])
            for teil, key in (("unterteil", "netz_u"), ("deckel", "netz_d"), ("abdeckung", "netz_a")):
                netze[teil].append((d[key][0] + off, d[key][1]))
            pts += [(x + t.x, y + t.y) for x, y in d["pts"]]
        daten = {}
        for teil, liste in netze.items():
            vs, ts, n = [], [], 0
            for v, tr in liste:
                vs.append(v)
                ts.append(tr + n)
                n += len(v)
            daten[teil + "_v"] = np.vstack(vs).astype(np.float32)
            daten[teil + "_t"] = np.vstack(ts).astype(np.int32)
        platte = teile[0].params["platte"]
        with skadis.CAD_LOCK:
            vv, vt = gui.netz(skadis.verbinder([(0.0, 0.0)], platte))
        daten["verbinder_v"], daten["verbinder_t"] = vv.astype(np.float32), vt.astype(np.int32)
        daten["platte_v"] = self.platten_daten[0].astype(np.float32)
        daten["platte_t"] = self.platten_daten[1].astype(np.int32)
        daten["pts"] = np.array(pts, dtype=np.float64).reshape(-1, 2)
        meta = dict(name="anordnung", titel=T("Skadis-Anordnung"),
                    info=T("{t} Teile  ·  {n} Verbinder").format(t=len(teile), n=len(pts)),
                    deckel_z=0.0, ausbau=0.0, platte=self.zeige_platte.isChecked(),
                    sichtbar=dict(deckel=self.zeige_deckel.isChecked(), verbinder=self.zeige_verbinder.isChecked(),
                                  abdeckung=self.zeige_verbinder.isChecked()))
        pfad = os.path.join(tempfile.gettempdir(), "skadis_vr_anordnung.npz")
        np.savez_compressed(pfad, meta=np.array(json.dumps(meta)), **daten)
        self.vr = QtCore.QProcess(self)
        self.vr.setProcessChannelMode(QtCore.QProcess.MergedChannels)
        self.vr.readyReadStandardOutput.connect(self._vr_ausgabe)
        self.vr.finished.connect(self._vr_ende)
        self.vr_meldung = ""
        self.vr.start(gui.sys.executable, ["-u", os.path.join(gui.HIER, "vr_ansicht.py"), pfad, "--lang", i18n.LANG])
        self.vr_knopf.setText(T("VR-Ansicht beenden"))
        self.statusBar().showMessage(T("VR-Ansicht startet … (Brille aufsetzen)"))

    def _vr_ausgabe(self):
        text = bytes(self.vr.readAllStandardOutput()).decode("utf-8", "replace")
        for zeile in text.splitlines():
            if zeile.startswith("@READY"):
                self.statusBar().showMessage(T("VR-Ansicht läuft ({rt}) – Menütaste links oder Spiegelfenster "
                                               "schließen zum Beenden").format(rt=zeile[6:].strip()))
            elif zeile.startswith("@ERROR"):
                self.vr_meldung = zeile[6:].strip()

    def _vr_ende(self, *_):
        self.vr_knopf.setText(T("In VR-Brille ansehen"))
        if self.vr_meldung:
            QtWidgets.QMessageBox.warning(self, T("VR-Ansicht"), self.vr_meldung)
        else:
            self.statusBar().showMessage(T("VR-Ansicht beendet"), 5000)

    def _vr_beenden(self):
        if self.vr is None or self.vr.state() == QtCore.QProcess.NotRunning:
            return
        gui.subprocess.run(["taskkill", "/T", "/F", "/PID", str(self.vr.processId())], capture_output=True,
                           creationflags=getattr(gui.subprocess, "CREATE_NO_WINDOW", 0))
        self.vr.waitForFinished(3000)

    # ---------------- Schließen ----------------
    def closeEvent(self, e):
        """Hauptfenster schließen: Teil-Editor und Zeichenfenster mit schließen, Anordnung merken."""
        if self.editor is not None:
            self.editor.close()
        if self.zeichner is not None:
            self.zeichner.close()
        self._vr_beenden()
        self.settings.setValue("spalten", self.p_spalten.value())
        self.settings.setValue("zeilen", self.p_zeilen.value())
        self.settings.setValue("befestigung", "true" if self.befestigung.isChecked() else "false")
        self.settings.setValue("letzte", json.dumps(self._daten()))
        self.knecht.fertig.disconnect(self._variante_fertig)
        self.knecht.stoppen()
        if getattr(self, "_vtk_init", False):
            self.vtk.Finalize()
            self._vtk_init = False
        super().closeEvent(e)


def grund_params(editor=None):
    """Einstellungen, die gezeichnete Teile vom Teil-Editor übernehmen (Rückwand, Platte, …): aus dem offenen
    Editor, sonst aus seinen gespeicherten Einstellungen."""
    if editor is not None:
        p = editor.params()
    else:
        s = QtCore.QSettings("SkadisGenerator", "GUI")
        p = dict(tiefe=float(s.value("tiefe", 25)), boden=float(s.value("boden", 3)),
                 platte=float(s.value("platte", skadis.PLATTE)), angeschnitten=s.value("angeschnitten") == "true")
    return dict(art="kanal", spalten=2, hoehe=40.0, richtung="vertikal", tiefe=p["tiefe"], boden=p["boden"],
                platte=p["platte"], kabel=[], lueftung=False, abgang_v=0.0, abgang_h=0.0, versatz_x=0.0, versatz_y=0.0,
                angeschnitten=bool(p["angeschnitten"]), platine=None)
