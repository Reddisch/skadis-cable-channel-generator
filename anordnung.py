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
import threading
import time
import traceback

import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets

from vtkmodules.qt.QVTKRenderWindowInteractor import QVTKRenderWindowInteractor
from vtkmodules.vtkCommonMath import vtkMatrix4x4
from vtkmodules.vtkFiltersCore import vtkFeatureEdges, vtkPolyDataNormals
from vtkmodules.vtkInteractionStyle import vtkInteractorStyleTrackballCamera
from vtkmodules.vtkRenderingCore import vtkActor, vtkPolyDataMapper, vtkPropPicker, vtkRenderer

import cadquery as cq
import farben
import symbole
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
def platten_netz(spalten, zeilen, dicke, z_vorne, kappen=(), muster=None):
    """Platte 0..spalten*20 × 0..zeilen*20 (plus Zusatzrand), Vorderseite bei z_vorne, Langlöcher 5 × 15 mm
    senkrecht. muster: Lochmuster statt dem der Plattengröße (Plattenverbund)."""
    m, rand = platten_form(spalten, zeilen)
    muster = m if muster is None else muster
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


def platten_loecher(spalten, zeilen, muster=None):
    """Menge der Lochmitten (gerundet) der Platte."""
    muster = platten_form(spalten, zeilen)[0] if muster is None else muster
    return {(round(RASTER / 2 + i * RASTER, 3), round(RASTER / 2 + j * RASTER, 3))
            for i in range(spalten) for j in range(zeilen) if (i + j) % 2 == muster}


def platte_cq(spalten, zeilen, dicke, kappen=(), muster=None):
    """Lochplatte als CAD-Körper (nur für den STEP-Export, dauert bei großen Platten etwas)."""
    B, H = spalten * RASTER, zeilen * RASTER
    r = platten_form(spalten, zeilen)[1]
    platte = cq.Workplane("XY").box(B + 2 * r, H + 2 * r, dicke, centered=False).translate((-r, -r, -dicke))
    loecher = sorted(platten_loecher(spalten, zeilen, muster))
    platte = platte.cut(cq.Workplane("XY").workplane(offset=-dicke - 1).pushPoints(loecher)
                        .slot2D(skadis.LOCH_L, skadis.LOCH_B, angle=90).extrude(dicke + 2))
    if kappen:
        platte = platte.union(cq.Workplane("XY").pushPoints(list(kappen)).circle(KAPPE_D / 2).extrude(KAPPE_H))
    return platte


# --------------------------------------------------------------------------------------
# Plattenverbund: mehrere Lochplatten nebeneinander
# --------------------------------------------------------------------------------------
# Eine Platte ist dict(sp, ze, gx, gy): Größe in Rasterfeldern und Lage ihres Felds links unten in ganzen
# Rasterfeldern (20 mm). Alle Platten liegen auf einem gemeinsamen Raster mit einem gemeinsamen Schachbrett-
# muster der Löcher – zwei IKEA-Platten Kante an Kante: zwischen den Lochfeldern bleibt genau ein Feld
# (2 × 10 mm Rand), das Muster läuft über die Fuge weiter. Teile passen so auch über eine Fuge.
SEITEN = {"rechts": (1, 0), "links": (-1, 0), "oben": (0, 1), "unten": (0, -1)}


def feste_groesse(sp, ze):
    """IKEA-Größen haben ein festes Lochmuster; eigene Größen bekommen das Muster des Verbunds."""
    return any((s, z) == (sp, ze) for _, s, z, *_ in PLATTEN if s)


def verbund_muster(platten):
    """Gemeinsames Muster: Loch im Rasterfeld (I, J), wenn (I + J) % 2 == Ergebnis."""
    p = platten[0]
    return (platten_form(p["sp"], p["ze"])[0] + p["gx"] + p["gy"]) % 2


def platte_muster(p, M):
    if feste_groesse(p["sp"], p["ze"]):
        return platten_form(p["sp"], p["ze"])[0]
    return (M + p["gx"] + p["gy"]) % 2


def platte_rechteck(p):
    """Außenmaß (mm) einer Platte im Verbund, mit Zusatzrand."""
    r = platten_form(p["sp"], p["ze"])[1]
    return (p["gx"] * RASTER - r, p["gy"] * RASTER - r, (p["gx"] + p["sp"]) * RASTER + r,
            (p["gy"] + p["ze"]) * RASTER + r)


def verbund_box(platten):
    """(Spalten, Zeilen) des umschließenden Rasters (nach normieren() beginnt es bei 0, 0)."""
    return max(p["gx"] + p["sp"] for p in platten), max(p["gy"] + p["ze"] for p in platten)


def verbund_rand(platten):
    return max(platten_form(p["sp"], p["ze"])[1] for p in platten)


def normieren(platten):
    """Verbund so verschieben, dass das Raster bei (0, 0) beginnt. Ergebnis: Verschiebung (Felder)."""
    dx, dy = -min(p["gx"] for p in platten), -min(p["gy"] for p in platten)
    for p in platten:
        p["gx"] += dx
        p["gy"] += dy
    return dx, dy


def verbund_loecher(platten):
    M = verbund_muster(platten)
    out = set()
    for p in platten:
        for x, y in platten_loecher(p["sp"], p["ze"], platte_muster(p, M)):
            out.add((round(x + p["gx"] * RASTER, 3), round(y + p["gy"] * RASTER, 3)))
    return out


def verbund_kappen(platten):
    """Mitten (mm) der Wandbefestigungs-Kappen aller Platten."""
    return [(x + p["gx"] * RASTER, y + p["gy"] * RASTER)
            for p in platten for x, y in befestigung_mitten(p["sp"], p["ze"])]


def verbund_netz(platten, dicke, z_vorne, mit_kappen=False):
    M = verbund_muster(platten)
    vs, ts, off = [], [], 0
    for p in platten:
        kappen = befestigung_mitten(p["sp"], p["ze"]) if mit_kappen else ()
        v, t = platten_netz(p["sp"], p["ze"], dicke, z_vorne, kappen, platte_muster(p, M))
        vs.append(v + np.array([p["gx"] * RASTER, p["gy"] * RASTER, 0.0]))
        ts.append(t + off)
        off += len(v)
    return np.vstack(vs), np.vstack(ts)


def verbund_cq(platten, dicke, mit_kappen=False):
    """[(Name, CAD-Körper)] je Platte, schon an ihrer Stelle."""
    M = verbund_muster(platten)
    out = []
    for i, p in enumerate(platten):
        kappen = befestigung_mitten(p["sp"], p["ze"]) if mit_kappen else ()
        k = platte_cq(p["sp"], p["ze"], dicke, kappen, platte_muster(p, M))
        out.append((f"Lochplatte_{i + 1}" if len(platten) > 1 else "Lochplatte",
                    k.translate((p["gx"] * RASTER, p["gy"] * RASTER, 0))))
    return out


def platten_ueberlappen(platten, neu=None, ohne=None):
    """Überlappt die Platte neu (oder irgendeine) eine andere? ohne: Index, der nicht zählt."""
    def schneiden(a, b):
        return min(a[2], b[2]) - max(a[0], b[0]) > 0.05 and min(a[3], b[3]) - max(a[1], b[1]) > 0.05
    if neu is not None:
        r = platte_rechteck(neu)
        return any(schneiden(r, platte_rechteck(p)) for i, p in enumerate(platten) if i != ohne)
    return any(schneiden(platte_rechteck(a), platte_rechteck(b))
               for i, a in enumerate(platten) for b in platten[i + 1:])


def anhaengen(platten, k, seite, sp, ze):
    """Neue Platte sp × ze bündig an Platte k (Seite rechts/links/oben/unten), Kante an Kante eingerastet:
    rechts/links unten bündig, oben/unten links bündig. Ergebnis: dict oder None, wenn dort schon eine liegt."""
    p = platten[k]
    fuge = math.ceil((platten_form(p["sp"], p["ze"])[1] + platten_form(sp, ze)[1]) / RASTER - 1e-9)
    sx, sy = SEITEN[seite]
    neu = dict(sp=sp, ze=ze, gx=p["gx"], gy=p["gy"])
    if sx > 0:
        neu["gx"] = p["gx"] + p["sp"] + fuge
    elif sx < 0:
        neu["gx"] = p["gx"] - sp - fuge
    elif sy > 0:
        neu["gy"] = p["gy"] + p["ze"] + fuge
    else:
        neu["gy"] = p["gy"] - ze - fuge
    # festes Lochmuster muss zum Verbund passen, sonst ein Feld entlang der Kante weiter
    if feste_groesse(sp, ze) and (platten_form(sp, ze)[0] + neu["gx"] + neu["gy"]) % 2 != verbund_muster(platten):
        neu["gy" if sx else "gx"] += 1
    return None if platten_ueberlappen(platten, neu) else neu


def auf_platten(rechtecke, x, y, platten, toleranz):
    """Liegen alle Rechtecke (verschoben um x/y) auf den Platten? (Raster aus Prüfpunkten, ≤ 5 mm Abstand)"""
    flaechen = [(a - toleranz, b - toleranz, c + toleranz, d + toleranz) for a, b, c, d in map(platte_rechteck, platten)]
    for r in rechtecke:
        x0, y0, x1, y1 = r[0] + x, r[1] + y, r[2] + x, r[3] + y
        for px in np.linspace(x0, x1, max(2, int(math.ceil((x1 - x0) / 5.0)) + 1)):
            for py in np.linspace(y0, y1, max(2, int(math.ceil((y1 - y0) / 5.0)) + 1)):
                if not any(a <= px <= c and b <= py <= d for a, b, c, d in flaechen):
                    return False
    return True


def in_fuge(x, y, platten):
    """Liegt ein Langloch-Punkt (mm) auf einer Stoßkante zwischen Platten (bzw. im Rand) – also auf einer Platte,
    aber in keinem Lochfeld? Dort gibt es kein Loch: kein Verbinder, aber auch kein Fehler."""
    e = 1e-6
    if any(p["gx"] * RASTER - e < x < (p["gx"] + p["sp"]) * RASTER + e and
           p["gy"] * RASTER - e < y < (p["gy"] + p["ze"]) * RASTER + e for p in platten):
        return False
    return any(a - 0.5 <= x <= c + 0.5 and b - 0.5 <= y <= d + 0.5 for a, b, c, d in map(platte_rechteck, platten))


def platten_name(p):
    name = next((text for text, s, z, *_ in PLATTEN if (s, z) == (p["sp"], p["ze"])), None)
    return T(name) if name else T("{sp} × {ze} Felder").format(sp=p["sp"], ze=p["ze"])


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
        if p.get("umriss"):                       # Gehäuse mit frei gezeichnetem Umriss
            return skadis.form_rechtecke(p["umriss"])
        if p["art"] in skadis.ABZWEIGE:
            lay = skadis.abzweig_layout(p["art"], p["richtung"], p["spalten"], p["hoehe"], p["abgang_v"], p["abgang_h"])
            x0, y0 = lay["bbox"][:2]
            return [(a - x0, b - y0, c - x0, d - y0) for a, b, c, d in lay["aussen"]]
        B, H = skadis.abmessungen(p["art"], p["spalten"], p["hoehe"], p["richtung"])
        return [(0.0, 0.0, B, H)]
    except skadis.ParameterFehler:
        return []


def kanal_enden(p):
    """Offene Enden eines Kanals/Abzweigs im Grundriss-Koordinatensystem:
    [(Seite, Lage der Stirnfläche quer zur Seite, a_außen, b_außen, a_innen, b_innen)] – Spannen entlang der
    Stirnfläche, innen = Kabelraum zwischen den Wänden."""
    if p.get("art") not in skadis.RICHTUNGEN or p["art"] == "gehaeuse":
        return []
    try:
        if p["art"] in skadis.ABZWEIGE:
            lay = skadis.abzweig_layout(p["art"], p["richtung"], p["spalten"], p["hoehe"], p["abgang_v"], p["abgang_h"])
            x0, y0 = lay["bbox"][:2]
            bx = tuple(v - (x0, y0)[i % 2] for i, v in enumerate(lay["bbox"]))
            hohl = [(a - x0, b - y0, c - x0, d - y0) for a, b, c, d in lay["hohl"]]
        else:
            B, H = skadis.abmessungen(p["art"], p["spalten"], p["hoehe"], p["richtung"])
            W = skadis.WAND
            bx = (0.0, 0.0, B, H)
            hohl = [(W, -1.0, B - W, H + 1.0)] if p["richtung"] == "vertikal" else [(-1.0, W, B + 1.0, H - W)]
    except (skadis.ParameterFehler, KeyError):
        return []
    W = skadis.WAND
    out = []
    for r in hohl:
        if r[3] > bx[3] + 0.1:
            out.append(("oben", bx[3], r[0] - W, r[2] + W, r[0], r[2]))
        if r[1] < bx[1] - 0.1:
            out.append(("unten", bx[1], r[0] - W, r[2] + W, r[0], r[2]))
        if r[2] > bx[2] + 0.1:
            out.append(("rechts", bx[2], r[1] - W, r[3] + W, r[1], r[3]))
        if r[0] < bx[0] - 0.1:
            out.append(("links", bx[0], r[1] - W, r[3] + W, r[1], r[3]))
    return out


GEGENUEBER = {"oben": "unten", "unten": "oben", "links": "rechts", "rechts": "links"}
EINSCHUB_MAX = skadis.WAND + 0.5      # so weit darf ein Kanalende in die Gehäusewand ragen (mm)
EINSCHUB_LUECKE = 0.5                 # so weit darf es davor enden und gilt trotzdem als angeschlossen


def anschluss_an(gehaeuse, gx, gy, kanal, kx, ky):
    """Kanalenden von kanal (Lage kx/ky), die an eine Wand des Gehäuses (Lage gx/gy) stoßen –
    als Parameter für skadis.kanal_anschluss (Gehäuse-Koordinaten)."""
    if gehaeuse.get("umriss"):
        return _anschluss_form(gehaeuse, gx, gy, kanal, kx, ky)
    r = grundriss(gehaeuse)
    if not r:
        return []
    B, H = r[0][2], r[0][3]
    W = skadis.WAND
    out = []
    for seite, n, aa, ba, ai, bi in kanal_enden(kanal):
        wand = GEGENUEBER[seite]
        if seite in ("oben", "unten"):
            n, aa, ba, ai, bi = n + ky - gy, aa + kx - gx, ba + kx - gx, ai + kx - gx, bi + kx - gx
            laenge = B
        else:
            n, aa, ba, ai, bi = n + kx - gx, aa + ky - gy, ba + ky - gy, ai + ky - gy, bi + ky - gy
            laenge = H
        # Einschub ab Außenkante der Wand: Kanalende „rechts“ stößt an die linke Gehäusewand (x = 0) usw.
        ein = {"rechts": n, "links": B - n, "oben": n, "unten": H - n}[seite]
        if not -EINSCHUB_LUECKE <= ein <= EINSCHUB_MAX:
            continue
        if ai < W - 0.01 or bi > laenge - W + 0.01 or aa < -0.5 or ba > laenge + 0.5:
            continue                                  # Kanal passt nicht ganz an diese Wand
        out.append([wand] + [round(v, 3) for v in (aa, ba, ai, bi, max(ein, 0.0))] +
                   [float(kanal.get("tiefe", 25.0)), float(kanal.get("boden", 2.0))])
    return out


def _anschluss_form(gehaeuse, gx, gy, kanal, kx, ky):
    """Wie anschluss_an für ein Gehäuse mit frei gezeichnetem Umriss: Kanalenden an waagerechten/senkrechten
    Wänden (an Schrägen gibt es keinen Anschluss)."""
    try:
        _, aussen, _ = skadis.form_konturen(gehaeuse["umriss"])
    except skadis.ParameterFehler:
        return []
    W = skadis.WAND
    out = []
    for seite, n, aa, ba, ai, bi in kanal_enden(kanal):
        wand = GEGENUEBER[seite]
        quer = seite in ("oben", "unten")                     # Stirnfläche liegt waagerecht
        n = n + (ky - gy if quer else kx - gx)
        d = kx - gx if quer else ky - gy
        aa, ba, ai, bi = aa + d, ba + d, ai + d, bi + d
        for (x0, y0), (x1, y1) in zip(aussen, aussen[1:] + aussen[:1]):
            # Wandtyp der Kante (Außenwand gegen den Uhrzeigersinn: Innenraum links der Laufrichtung)
            if abs(y0 - y1) < 1e-6 and quer:
                typ, c, l0, l1 = ("unten" if x1 > x0 else "oben"), y0, min(x0, x1), max(x0, x1)
            elif abs(x0 - x1) < 1e-6 and not quer:
                typ, c, l0, l1 = ("rechts" if y1 > y0 else "links"), x0, min(y0, y1), max(y0, y1)
            else:
                continue
            if typ != wand:
                continue
            ein = n - c if wand in ("links", "unten") else c - n
            if not -EINSCHUB_LUECKE <= ein <= EINSCHUB_MAX:
                continue
            if ai < l0 + W - 0.01 or bi > l1 - W + 0.01 or aa < l0 - 0.5 or ba > l1 + 0.5:
                continue
            out.append([wand] + [round(v, 3) for v in (aa, ba, ai, bi, max(ein, 0.0))] +
                       [float(kanal.get("tiefe", 25.0)), float(kanal.get("boden", 2.0)), round(c, 3)])
            break
    return out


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
    # Abgänge drehen mit: (unten, oben) / (links, rechts) – im UZS wird links -> oben, unten -> links usw.
    (lu, lo), (ll, lr) = skadis.abgang_paar(p.get("abgang_v", 0.0)), skadis.abgang_paar(p.get("abgang_h", 0.0))
    if uzs:
        p["abgang_v"], p["abgang_h"] = skadis.abgang_wert(lr, ll), skadis.abgang_wert(lu, lo)
    else:
        p["abgang_v"], p["abgang_h"] = skadis.abgang_wert(ll, lr), skadis.abgang_wert(lo, lu)
    if p.get("umriss"):                              # Umriss drehen, wieder ab (0, 0)
        pts = [(y, -x) if uzs else (-y, x) for x, y in p["umriss"]]
        mx, my = min(q[0] for q in pts), min(q[1] for q in pts)
        p["umriss"] = [[round(x - mx, 3), round(y - my, 3)] for x, y in pts]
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
    n = skadis.auto_name(p["art"], p["spalten"], p["hoehe"], p["tiefe"], p["richtung"], p["abgang_v"],
                         p["abgang_h"], vx, vy, p.get("angeschnitten", False), p.get("platine"))
    if p.get("umriss"):                       # Gehäuse mit frei gezeichnetem Umriss
        n += "_form-" + hashlib.sha1(json.dumps(p["umriss"]).encode()).hexdigest()[:5]
    if p.get("anschluesse"):                  # Gehäuse mit Kanalanschlüssen: eigener Name je Ausschnitt-Satz
        n += f"_anschl{len(p['anschluesse'])}-" + hashlib.sha1(
            json.dumps(p["anschluesse"]).encode()).hexdigest()[:5]
    return n


def bauteil(p, hx, hy):
    """CAD-Körper einer Teil-Variante (Lochmuster im Teil um hx/hy verschoben, siehe skadis.loch_versatz)."""
    return skadis.bauteil(**{**p, "kabel": tuple(p["kabel"]), "versatz_x": -hx, "versatz_y": -hy,
                             "anschluesse": tuple(tuple(a) for a in p.get("anschluesse", ()))})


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


def _berechne_im_prozess(p, hx, hy, sprache):
    """Einstieg für die Arbeitsprozesse: Sprache wie im Hauptprogramm (Fehlermeldungen), dann rechnen."""
    i18n.set_language(sprache)
    return berechne(p, hx, hy)


def anzahl_prozesse():
    """So viele Teile werden gleichzeitig berechnet: etwa ein Prozess je echtem Kern (logische Kerne / 2),
    höchstens 8 – jeder Prozess braucht einige 100 MB Speicher."""
    return max(1, min(8, (os.cpu_count() or 2) // 2))


WAECHTER_S = 120     # so lange ohne ein einziges Ergebnis (bei offenen Aufträgen) gelten die Prozesse als hängend


class Rechenknecht(QtCore.QThread):
    """Berechnet Teil-Varianten im Hintergrund – mehrere gleichzeitig in eigenen Prozessen (OpenCascade rechnet
    in Threads nicht parallel). Klappt das nicht (z. B. Prozess abgestürzt), wird im Thread weitergerechnet.

    Wächter: Kommt WAECHTER_S lang kein Ergebnis zurück, obwohl Aufträge offen sind, werden die Prozesse beendet
    und die offenen Aufträge neu verteilt; beim zweiten Mal wird für den Rest der Sitzung im Thread gerechnet
    (ein Kern, wie früher). Verspätete Ergebnisse der alten Prozesse werden verworfen."""
    fertig = QtCore.Signal(object, object)
    hinweis = QtCore.Signal(str)

    def __init__(self):
        super().__init__()
        self.auftraege = queue.Queue()
        self.pool = None
        self.offen = {}                  # Nr -> Auftrag (vkey, params, hx, hy), im Prozess-Pool unterwegs
        self.nr = 0
        self.sperre = threading.Lock()
        self.fortschritt = time.monotonic()  # letztes Ergebnis bzw. Beginn der Arbeit
        self.neustarts = 0
        self.nur_thread = False

    def auftrag(self, vkey, params, hx, hy):
        self.auftraege.put((vkey, params, hx, hy))

    def _pool_beenden(self):
        pool, self.pool = self.pool, None
        if pool is None:
            return
        for proz in list((getattr(pool, "_processes", None) or {}).values()):
            try:
                proz.terminate()
            except Exception:  # noqa: BLE001
                pass
        try:
            pool.shutdown(wait=False, cancel_futures=True)
        except Exception:  # noqa: BLE001
            pass

    def stoppen(self):
        self.auftraege.put(None)
        self.wait(30000)
        self._pool_beenden()              # laufende Berechnungen nicht abwarten

    def _pool(self):
        if self.pool is None and not self.nur_thread and anzahl_prozesse() > 1:
            try:
                import multiprocessing
                from concurrent.futures import ProcessPoolExecutor
                self.pool = ProcessPoolExecutor(anzahl_prozesse(), mp_context=multiprocessing.get_context("spawn"))
            except Exception:  # noqa: BLE001
                self.pool = None
        return self.pool

    def _erledigt(self, nr, zukunft):
        with self.sperre:
            job = self.offen.pop(nr, None)
            if job is not None:
                self.fortschritt = time.monotonic()
        if job is None:                   # vom Wächter schon neu vergeben: verspätetes Ergebnis verwerfen
            return
        try:
            erg = zukunft.result()
        except Exception:  # noqa: BLE001 – Prozess weg o. Ä.: hier rechnen
            erg = berechne(*job[1:])
        self.fertig.emit(job[0], erg)

    def _abschicken(self, job):
        vkey, p, hx, hy = job
        pool = self._pool()
        if pool is not None:
            with self.sperre:
                self.nr += 1
                nr = self.nr
                if not self.offen:
                    self.fortschritt = time.monotonic()
                self.offen[nr] = job
            try:
                z = pool.submit(_berechne_im_prozess, p, hx, hy, i18n.LANG)
                z.add_done_callback(lambda z, nr=nr: self._erledigt(nr, z))
                return
            except Exception:  # noqa: BLE001 – Pool kaputt: diesen Auftrag hier rechnen
                with self.sperre:
                    self.offen.pop(nr, None)
                self.pool = None
        self.fertig.emit(vkey, berechne(p, hx, hy))

    def _waechter(self):
        with self.sperre:
            if not self.offen or time.monotonic() - self.fortschritt < WAECHTER_S:
                return
            haengend = list(self.offen.values())
            self.offen.clear()
            self.fortschritt = time.monotonic()
        self._pool_beenden()
        self.neustarts += 1
        if self.neustarts >= 2:
            self.nur_thread = True
            self.hinweis.emit(T("Die Berechnung hing erneut – es wird jetzt nur noch auf einem Kern gerechnet "
                                "(langsamer, aber sicher)."))
        else:
            self.hinweis.emit(T("Die Berechnung hing – die Rechenprozesse wurden neu gestartet."))
        for job in haengend:
            self._abschicken(job)

    def run(self):
        while True:
            try:
                job = self.auftraege.get(timeout=5)
            except queue.Empty:
                self._waechter()
                continue
            if job is None:
                return
            self._abschicken(job)
            self._waechter()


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
# „Projekt speichern“: diese Einstellungsgruppen kommen mit in die Datei (ohne Sprache, Ordner und die
# zuletzt offene Anordnung – die steht ohnehin im Projekt)
PROJEKT_GRUPPEN = ("Anordnung", "GUI", "Zeichnen", "Planen", "Farben")
PROJEKT_OHNE = {("GUI", "sprache"), ("GUI", "ordner"), ("Anordnung", "ordner"), ("Anordnung", "letzte")}

VARIANTEN = {}     # berechnete Teil-Varianten (Netze) – überdauern das Schließen des Fensters
BASIS = {}


class AnordnungsFenster(QtWidgets.QMainWindow):
    def __init__(self):
        super().__init__()
        self.editor = None          # Teil-Editor (skadis_gui.Hauptfenster), wird bei Bedarf geöffnet
        self.zeichner = None        # Fenster „Kanal zeichnen“
        self.planer = None          # Fenster „Kanalverlauf planen“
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
        self.platten = [dict(sp=27, ze=27, gx=0, gy=0)]   # Plattenverbund, siehe verbund_*()
        self.p_aktiv = 0                                    # Platte, deren Größe die Felder zeigen
        self.kappen = []            # Mitten der Wandbefestigungs-Kappen (wenn eingeblendet)
        self.vr = None
        self.knecht = Rechenknecht()
        self.knecht.fertig.connect(self._variante_fertig)
        self.knecht.hinweis.connect(lambda text: self.statusBar().showMessage(text, 20000))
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
        self._dateimenue()
        self._sprachmenue()
        farben.menue_einrichten(self)
        farben.melder.geaendert.connect(self._farben_neu)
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
        # weitere Platten anhängen
        self.platten_liste = QtWidgets.QListWidget()
        self.platten_liste.setMaximumHeight(78)
        self.platten_liste.setToolTip(T("Platte wählen – Größe, Verschieben und Entfernen gelten für sie."))
        self.platten_liste.currentRowChanged.connect(self._platte_gewaehlt)
        f.addRow(T("Platten:"), self.platten_liste)
        anh = QtWidgets.QHBoxLayout()
        for seite in ("links", "rechts", "oben", "unten"):
            b = QtWidgets.QPushButton(symbole.icon("➕"), T(seite))
            b.setToolTip(T("Gleich große Platte {s} an die gewählte anhängen (rastet Kante an Kante ein)").format(
                s=T(seite)))
            b.clicked.connect(lambda _=False, x=seite: self.platte_anhaengen(x))
            anh.addWidget(b)
        f.addRow(T("Anhängen:"), anh)
        sch = QtWidgets.QHBoxLayout()
        for text, dx, dy in (("←", -1, 0), ("→", 1, 0), ("↑", 0, 1), ("↓", 0, -1)):
            b = QtWidgets.QPushButton(text)
            b.setToolTip(T("Gewählte Platte um 2 Felder (40 mm) verschieben – Teile darauf wandern mit"))
            b.clicked.connect(lambda _=False, x=dx, y=dy: self.platte_schieben(x, y))
            sch.addWidget(b)
        self.p_entfernen = QtWidgets.QPushButton(T("Entfernen"))
        self.p_entfernen.setToolTip(T("Gewählte Platte entfernen (die Teile bleiben liegen)"))
        self.p_entfernen.clicked.connect(self.platte_entfernen)
        sch.addWidget(self.p_entfernen)
        f.addRow(T("Platte:"), sch)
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
        planen = QtWidgets.QPushButton(T("Verlauf planen …"))
        planen.setMinimumHeight(34)
        planen.setToolTip(T("Öffnet ein Fenster, in dem der ganze Kanalverlauf als Mittellinien gezeichnet wird "
                            "(nur waagerecht/senkrecht).\nBeim Übernehmen entstehen daraus mit der eingestellten "
                            "Breite Kanäle, Winkel, T-Stücke und Kreuzungen;\ndie Arme werden so lang, wie das "
                            "Druckbett erlaubt, der Stoß liegt möglichst mittig."))
        planen.clicked.connect(self.planer_oeffnen)
        neu_zeile.addWidget(editor)
        neu_zeile.addWidget(zeichnen)
        neu_zeile.addWidget(planen)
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
        # Ein-/Ausblenden: Knöpfe über der 3D-Ansicht (siehe _ansicht)
        self.zeige_deckel = gui.anzeige_schalter("Deckel")
        self.zeige_verbinder = gui.anzeige_schalter("Verbinder")
        self.zeige_abdeckung = gui.anzeige_schalter("Verriegelung")
        self.zeige_platte = gui.anzeige_schalter("Lochplatte")
        for cb in (self.zeige_deckel, self.zeige_verbinder, self.zeige_abdeckung, self.zeige_platte):
            cb.toggled.connect(self._sichtbarkeit)
        self.vr_knopf = QtWidgets.QPushButton(T("In VR-Brille ansehen"))
        self.vr_knopf.clicked.connect(self.vr_umschalten)
        f3.addWidget(self.vr_knopf)
        lay.addWidget(g3)

        g4 = QtWidgets.QGroupBox(T("Datei"))
        l4 = QtWidgets.QGridLayout(g4)
        knoepfe = [(T("Projekt speichern …"), self.projekt_speichern), (T("Projekt laden …"), self.projekt_laden),
                   (T("Nur Anordnung speichern …"), self.speichern), (T("Nur Anordnung laden …"), self.laden),
                   (T("Stückliste …"), self.stueckliste), (T("Alle Teile als STEP …"), self.teile_exportieren),
                   (T("Anordnung als STEP …"), self.anordnung_exportieren),
                   (T("Gewähltes Teil als STEP …"), self.teil_exportieren)]
        for i, (text, fn) in enumerate(knoepfe):
            b = QtWidgets.QPushButton(text)
            b.clicked.connect(fn)
            if i == 0:
                b.setToolTip(T("Speichert alles: Anordnung, Plan, Zeichnung, Teil-Editor, Farbprofile und alle "
                               "Einstellungen"))
            if fn == self.teil_exportieren:
                b.setToolTip(T("Das angeklickte Teil als STEP speichern: Unterteil und Deckel (Deckel in "
                               "Drucklage)"))
            l4.addWidget(b, i // 2, i % 2)
        self.step_platte = QtWidgets.QCheckBox(T("Anordnung mit Lochplatte (dauert länger)"))
        l4.addWidget(self.step_platte, 4, 0, 1, 2)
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
        lay.addLayout(gui.anzeige_leiste([self.zeige_deckel, self.zeige_verbinder, self.zeige_abdeckung,
                                          self.zeige_platte]))

        self.vtk = QVTKRenderWindowInteractor(w)
        self.vtk.setFocusPolicy(QtCore.Qt.StrongFocus)
        lay.addWidget(self.vtk, 1)
        self.ren = vtkRenderer()
        self.ren.GradientBackgroundOn()
        self.ren.SetBackground(*farben.f("hintergrund"))
        self.ren.SetBackground2(*farben.f("hintergrund2"))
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
        import sanduhr
        self.warte = sanduhr.Sanduhr(self.vtk, T("wird berechnet …"))
        self.warte.move(12, 12)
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
        try:
            platten = [dict(sp=int(p["sp"]), ze=int(p["ze"]), gx=int(p["gx"]), gy=int(p["gy"]))
                       for p in json.loads(self.settings.value("platten", "") or "[]")]
        except (TypeError, ValueError, KeyError):
            platten = []
        self.platten = platten or [dict(sp=sp, ze=ze, gx=0, gy=0)]
        self.p_aktiv = 0
        self._setze_platte(self.platten[0]["sp"], self.platten[0]["ze"])
        self._platten_liste_neu()

    def _platten_liste_neu(self):
        self.platten_liste.blockSignals(True)
        self.platten_liste.clear()
        for i, p in enumerate(self.platten):
            self.platten_liste.addItem(f"{i + 1}. {platten_name(p)}")
        self.platten_liste.setCurrentRow(self.p_aktiv)
        self.platten_liste.blockSignals(False)
        self.p_entfernen.setEnabled(len(self.platten) > 1)

    def _platte_gewaehlt(self, zeile):
        if 0 <= zeile < len(self.platten):
            self.p_aktiv = zeile
            self._setze_platte(self.platten[zeile]["sp"], self.platten[zeile]["ze"])
            self._platte_info()

    def _verbund_verschieben(self, dx, dy, teile=None):
        """Teile um dx/dy Rasterfelder mitnehmen (Verbund normiert oder Platte verschoben)."""
        if not (dx or dy):
            return
        for t in (self.teile if teile is None else teile):
            t.x += dx * RASTER
            t.y += dy * RASTER
            self._lage_setzen(t)
            if t.variante is not None:
                self._variante_pruefen(t)

    def _teile_auf(self, p):
        """Teile, deren Mitte auf der Platte p liegt."""
        x0, y0, x1, y1 = platte_rechteck(p)
        out = []
        for t in self.teile:
            r = grundriss(t.params)
            if r:
                mx = t.x + (min(a[0] for a in r) + max(a[2] for a in r)) / 2
                my = t.y + (min(a[1] for a in r) + max(a[3] for a in r)) / 2
                if x0 <= mx <= x1 and y0 <= my <= y1:
                    out.append(t)
        return out

    def platte_anhaengen(self, seite):
        p = self.platten[self.p_aktiv]
        neu = anhaengen(self.platten, self.p_aktiv, seite, p["sp"], p["ze"])
        if neu is None:
            self.statusBar().showMessage(T("Dort liegt schon eine Platte."), 6000)
            return
        self.platten.append(neu)
        self._verbund_verschieben(*normieren(self.platten))
        self.p_aktiv = len(self.platten) - 1
        self._platten_liste_neu()
        self._platte_neu()
        self.einpassen()
        self.statusBar().showMessage(T("Platte angehängt."), 6000)

    def platte_schieben(self, dx, dy):
        p = self.platten[self.p_aktiv]
        neu = dict(p, gx=p["gx"] + 2 * dx, gy=p["gy"] + 2 * dy)        # 2 Felder: Lochmuster bleibt gleich
        if platten_ueberlappen(self.platten, neu, ohne=self.p_aktiv):
            self.statusBar().showMessage(T("Dort liegt schon eine Platte."), 6000)
            return
        mit = self._teile_auf(p)
        self.platten[self.p_aktiv] = neu
        self._verbund_verschieben(2 * dx, 2 * dy, mit)
        self._verbund_verschieben(*normieren(self.platten))
        self._platte_neu()

    def platte_entfernen(self):
        if len(self.platten) < 2:
            return
        del self.platten[self.p_aktiv]
        self.p_aktiv = min(self.p_aktiv, len(self.platten) - 1)
        self._verbund_verschieben(*normieren(self.platten))
        self._setze_platte(self.platten[self.p_aktiv]["sp"], self.platten[self.p_aktiv]["ze"])
        self._platten_liste_neu()
        self._platte_neu()
        self.einpassen()

    def verbund_groesse(self):
        """(Spalten, Zeilen) des umschließenden Rasters aller Platten."""
        return verbund_box(self.platten)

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

    def _platte_info(self):
        sp, ze = self.p_spalten.value(), self.p_zeilen.value()
        text = T("{b} × {h} mm, {n} Löcher").format(
            b=i18n.zahl(f"{sp * RASTER + 2 * platten_form(sp, ze)[1]:g}"),
            h=i18n.zahl(f"{ze * RASTER + 2 * platten_form(sp, ze)[1]:g}"), n=len(platten_loecher(sp, ze)))
        if len(self.platten) > 1:
            r = [platte_rechteck(p) for p in self.platten]
            text += "<br>" + T("Zusammen: {n} Platten, {b} × {h} mm, {l} Löcher").format(
                n=len(self.platten), b=i18n.zahl(f"{max(a[2] for a in r) - min(a[0] for a in r):g}"),
                h=i18n.zahl(f"{max(a[3] for a in r) - min(a[1] for a in r):g}"), l=len(self.loecher))
        if platten_ueberlappen(self.platten):
            text += "<br><span style='color:#e65a50'>⚠ " + T("Platten überlappen") + "</span>"
        self.p_info.setText(text)

    def _platte_neu(self, *_):
        sp, ze = self.p_spalten.value(), self.p_zeilen.value()
        self.groesse.blockSignals(True)
        self.groesse.setCurrentIndex(self._groesse_index(sp, ze))
        self.groesse.blockSignals(False)
        self.p_aktiv = min(self.p_aktiv, len(self.platten) - 1)
        if (self.platten[self.p_aktiv]["sp"], self.platten[self.p_aktiv]["ze"]) != (sp, ze):
            self.platten[self.p_aktiv].update(sp=sp, ze=ze)       # Größe der gewählten Platte geändert
            self._platten_liste_neu()
        if self.platte_actor is not None:
            self.ren.RemoveActor(self.platte_actor)
        self.befestigung.setEnabled(any((p["sp"], p["ze"]) in BEFESTIGUNG for p in self.platten))
        self.kappen = verbund_kappen(self.platten) if self.befestigung.isChecked() else []
        self.platten_daten = verbund_netz(self.platten, self.dicke(), -gui.PLATTE_ABSTAND, self.befestigung.isChecked())
        m = vtkPolyDataMapper()
        m.SetInputData(gui.polydata(*self.platten_daten))
        self.platte_actor = vtkActor()
        self.platte_actor.SetMapper(m)
        self.platte_actor.GetProperty().SetColor(*farben.f("platte"))
        self.platte_actor.PickableOff()
        self.platte_actor.SetVisibility(self.zeige_platte.isChecked())
        self.ren.AddActor(self.platte_actor)
        self.loecher = verbund_loecher(self.platten)
        self._platte_info()
        for fenster in (self.zeichner, self.planer):   # Zeichenflächen an die neue Plattengröße anpassen
            if fenster is not None:
                fenster.flaeche.groesse_neu()
                fenster.neu_berechnen()
        self._pruefen()
        self._render()

    def dicke(self):
        return float(grund_params(self.editor)["platte"])

    # ---------------- Kamera ----------------
    def _kamera(self, richtung, oben):
        sp, ze = self.verbund_groesse()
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
        if self.planer is not None and self.planer.isVisible():
            self.planer.neu_berechnen()           # vorhandene Teile fließen in den Plan ein
        self.vr_planen()

    def vr_planen(self):
        """Läuft die VR-Ansicht, bekommt sie demnächst den neuen Stand."""
        if getattr(self, "vr_steuerung", None) is not None:
            self.vr_steuerung.planen()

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

    def planer_oeffnen(self):
        if self.planer is None:
            import kanal_plan
            self.planer = kanal_plan.PlanFenster(self)
        self.planer.show()
        self.planer.sanduhr.setVisible(bool(self.angefragt))
        self.planer.raise_()
        self.planer.activateWindow()

    def _dateimenue(self):
        menue = self.menuBar().addMenu(T("Datei"))
        for text, kurz, fn in ((T("Projekt speichern …"), QtGui.QKeySequence.Save, self.projekt_speichern),
                               (T("Projekt laden …"), QtGui.QKeySequence.Open, self.projekt_laden),
                               (None, None, None),
                               (T("Nur Anordnung speichern …"), None, self.speichern),
                               (T("Nur Anordnung laden …"), None, self.laden),
                               (None, None, None),
                               (T("Gewähltes Teil als STEP …"), QtGui.QKeySequence("Ctrl+E"), self.teil_exportieren),
                               (T("Alle Teile als STEP …"), None, self.teile_exportieren),
                               (T("Anordnung als STEP …"), None, self.anordnung_exportieren)):
            if text is None:
                menue.addSeparator()
                continue
            a = menue.addAction(text)
            if kurz is not None:
                a.setShortcut(kurz)
            a.triggered.connect(fn)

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
        muster = verbund_muster(self.platten)       # Feld links unten ohne Loch: erstes Loch eine Spalte weiter
        return RASTER / 2 + muster * RASTER - px, RASTER / 2 - py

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
        self._warte_zeigen(True)

    def _warte_zeigen(self, an):
        """Sanduhr über der 3D-Ansicht – und im Planfenster, solange die Anordnung Teile berechnet."""
        self.warte.setVisible(an)
        if self.planer is not None:
            self.planer.sanduhr.setVisible(an and self.planer.isVisible())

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
                if weg and getattr(self, "vr_steuerung", None) is not None and self.vr_steuerung.sock is not None:
                    self.vr_steuerung.meldung(T("Teil kann nicht erzeugt werden") + ": " + daten["fehler"])
                elif weg:
                    QtWidgets.QMessageBox.warning(self, T("Teil kann nicht erzeugt werden"), daten["fehler"])
            else:
                self.basis[pkey] = daten["pts"][0]
        for t in self.teile:
            if t.pkey == pkey:
                self._variante_pruefen(t)
        if not self.angefragt:
            self._warte_zeigen(False)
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
        for art, key in (("u", "netz_u"), ("d", "netz_d")):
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
        self._verbinder_actors(teil)
        self._lage_setzen(teil)
        self._farben(teil)
        self._sichtbarkeit()

    def sichtbare_pts(self, teil):
        """Langloch-Punkte (im Teil) mit Verbinder – ohne die auf einer Stoßkante zwischen zwei Platten."""
        pts = self.varianten.get(teil.variante, {}).get("pts", []) if teil.variante is not None else []
        return [(px, py) for px, py in pts if not in_fuge(px + teil.x, py + teil.y, self.platten)]

    def _einzel(self, dicke):
        """Mapper für einen Verbinder und eine Verriegelung im Ursprung (je Plattendicke einmal)."""
        cache = self.__dict__.setdefault("_einzel_cache", {})
        if dicke not in cache:
            with skadis.CAD_LOCK:
                v = gui.netz(skadis.verbinder([(0.0, 0.0)], dicke))
                a = gui.netz(skadis.abdeckung([(0.0, 0.0)], dicke))
            cache[dicke] = {"v": _mapper(*v), "a": _mapper(*a)}
        return cache[dicke]

    def _verbinder_actors(self, teil):
        """Verbinder + Verriegelung je Langloch einzeln – auf Stoßkanten entfallen sie."""
        for a, typ in teil.actors:
            if typ[0] in "va":
                self.ren.RemoveActor(a)
                self.actor_teil.pop(a, None)
        teil.actors = [(a, typ) for a, typ in teil.actors if typ[0] not in "va"]
        pts = self.sichtbare_pts(teil)
        teil.sicht = tuple(pts)
        if not pts:
            return
        einzel = self._einzel(float(teil.params.get("platte", skadis.PLATTE)))
        zeige = {"v": self.zeige_verbinder.isChecked(), "a": self.zeige_abdeckung.isChecked()}
        for px, py in pts:
            M = vtkMatrix4x4()
            M.SetElement(0, 3, px)
            M.SetElement(1, 3, py)
            for art in "va":
                fl, ka = einzel[art]
                for m, typ in ((fl, art), (ka, art + "e")):
                    a = vtkActor()
                    a.SetMapper(m)
                    if typ == art:
                        a.GetProperty().SetSpecular(0.25)
                        a.GetProperty().SetSpecularPower(25)
                    else:
                        a.GetProperty().SetLineWidth(1.2)
                    a.SetUserMatrix(M)
                    a.SetPosition(teil.x, teil.y, 0.0)
                    a.SetVisibility(zeige[art])
                    teil.actors.append((a, typ))
                    self.actor_teil[a] = teil
                    self.ren.AddActor(a)

    def _farben(self, teil):
        gewaehlt = teil is self.gewaehlt
        rot = bool(teil.fehler or teil.warnung)
        f = farben.f
        farbe = {"u": FARBE_FEHLER if rot else (FARBE_WAHL if gewaehlt else f(farben.unterteil_key(teil.params["art"]))),
                 "d": FARBE_FEHLER if rot else (DECKEL_WAHL if gewaehlt else f(farben.deckel_key(teil.params["art"]))),
                 "v": f("verbinder"), "a": f("abdeckung")}
        for a, typ in teil.actors:
            p = a.GetProperty()
            if typ.endswith("e"):
                p.SetColor(*(KANTE_WAHL if gewaehlt and typ in ("ue", "de") else (0.12, 0.12, 0.14)))
                p.SetLineWidth(2.5 if gewaehlt and typ in ("ue", "de") else 1.2)
            else:
                p.SetColor(*farbe[typ])
            p.SetOpacity(1.0)

    def _farben_neu(self):
        """Farbprofil gewechselt / im Dialog geändert: alles neu einfärben."""
        self.ren.SetBackground(*farben.f("hintergrund"))
        self.ren.SetBackground2(*farben.f("hintergrund2"))
        if self.platte_actor is not None:
            self.platte_actor.GetProperty().SetColor(*farben.f("platte"))
        for t in self.teile:
            self._farben(t)
        self._render()

    def _sichtbarkeit(self, *_):
        if self.platte_actor is not None:
            self.platte_actor.SetVisibility(self.zeige_platte.isChecked())
        for t in self.teile:
            for a, typ in t.actors:
                if typ[0] == "d":
                    a.SetVisibility(self.zeige_deckel.isChecked())
                elif typ[0] == "v":
                    a.SetVisibility(self.zeige_verbinder.isChecked())
                elif typ[0] == "a":
                    a.SetVisibility(self.zeige_abdeckung.isChecked())
        self._render()

    def _platz_suchen(self, teil):
        """Neues Teil: freie Stelle auf der Platte (zuerst neben dem Vorbild, sonst von oben links)."""
        rechtecke = grundriss(teil.params)
        if not rechtecke:
            return
        B = max(r[2] for r in rechtecke)
        H = max(r[3] for r in rechtecke)
        x0, y0 = self._ursprung(teil)
        W, Hp = (n * RASTER for n in self.verbund_groesse())
        toleranz = skadis.ueberstand() + 0.05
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
            if ex < -1e-6 or ey < -1e-6 or ex + B > W + 1e-6 or ey + H > Hp + 1e-6 or \
                    not auf_platten(rechtecke, ex, ey, self.platten, toleranz):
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

    def _anschluesse_aktualisieren(self):
        """Gehäuse: Kanalenden, die an eine Wand stoßen -> Ausschnitt + Kabeldurchgang (Teilparameter
        „anschluesse“). Solche Paare gelten nicht als Überlappung."""
        self.anschluss_paare = set()
        kanaele = [k for k in self.teile if k.params["art"] != "gehaeuse" and not k.neu and not k.fehler]
        for g in self.teile:
            if g.params["art"] != "gehaeuse" or g.neu:
                continue
            neu = []
            for k in kanaele:
                a = anschluss_an(g.params, g.x, g.y, k.params, k.x, k.y)
                if a:
                    neu += a
                    self.anschluss_paare.add((id(g), id(k)))
            neu.sort()
            if neu == g.params.get("anschluesse", []):
                continue
            alt = g.pkey
            g.params = {k: v for k, v in g.params.items() if k != "anschluesse"}   # neues dict: der Rechen-
            if neu:                                                               # Thread hält evtl. das alte
                g.params["anschluesse"] = neu
            g.pkey = pschluessel(g.params)
            if alt in self.basis and g.pkey not in self.basis:
                self.basis[g.pkey] = self.basis[alt]      # Ausschnitte ändern die Langlöcher nicht
            self._variante_pruefen(g)

    def _pruefen(self):
        """Überlappungen, Überstand über die Platte und Verbinder ohne Plattenloch markieren."""
        self._anschluesse_aktualisieren()
        paare = self.anschluss_paare
        toleranz = skadis.ueberstand() + 0.05
        fertige = [t for t in self.teile if t.variante is not None]
        for t in fertige:
            meldungen = []
            rechtecke = grundriss(t.params)
            # Wandüberstand über das Raster darf über die Plattenkante ragen; der Zusatzrand gehört zur Platte
            if not auf_platten(rechtecke, t.x, t.y, self.platten, toleranz):
                meldungen.append(T("ragt über die Lochplatte"))
            andere = [i + 1 for i, o in enumerate(self.teile) if o is not t and o.variante is not None
                      and (id(t), id(o)) not in paare and (id(o), id(t)) not in paare
                      and self._ueberlappen(rechtecke, t.x, t.y, o)]
            if andere:
                meldungen.append(T("überlappt mit Teil {n}").format(n=", ".join(map(str, andere))))
            if tuple(self.sichtbare_pts(t)) != getattr(t, "sicht", None):
                self._verbinder_actors(t)          # Stoßkante: Verbinder dort weglassen
            ohne = sum((round(px + t.x, 3), round(py + t.y, 3)) not in self.loecher for px, py in t.sicht)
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
        ze = round((self.verbund_groesse()[1] * RASTER - oben) / (RASTER / 2)) / 2 + 1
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
                    platte=dict(spalten=self.platten[0]["sp"], zeilen=self.platten[0]["ze"]),
                    platten=[dict(p) for p in self.platten],
                    teile=[dict(params=t.params, x=round(t.x, 4), y=round(t.y, 4)) for t in self.teile])

    def _aus_daten(self, d):
        if d.get("format") != "skadis-anordnung":
            raise ValueError(T("Keine Skadis-Anordnung"))
        for t in self.teile:
            self._actors_weg(t)
        self.teile = []
        self.gewaehlt = None
        pl = d.get("platte", {})
        platten = [dict(sp=int(p["sp"]), ze=int(p["ze"]), gx=int(p["gx"]), gy=int(p["gy"]))
                   for p in d.get("platten") or []]
        self.platten = platten or [dict(sp=int(pl.get("spalten", 28)), ze=int(pl.get("zeilen", 28)), gx=0, gy=0)]
        self.p_aktiv = 0
        self._setze_platte(self.platten[0]["sp"], self.platten[0]["ze"])
        self._platten_liste_neu()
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

    # ---------------- Projekt (Anordnung + alle Einstellungen) ----------------
    def _alles_merken(self):
        """Den Zustand aller offenen Fenster in die Einstellungen schreiben."""
        if self.editor is not None:
            self.editor.einstellungen_speichern()
        for fenster in (self.zeichner, self.planer):
            if fenster is not None:
                fenster.speichern()
        self._einstellungen_merken()

    def projekt_daten(self):
        self._alles_merken()
        einstellungen = {}
        for gruppe in PROJEKT_GRUPPEN:
            s = QtCore.QSettings("SkadisGenerator", gruppe)
            werte = {}
            for k in s.allKeys():
                if (gruppe, k) in PROJEKT_OHNE:
                    continue
                v = s.value(k)
                try:
                    json.dumps(v)
                except TypeError:
                    v = str(v)
                werte[k] = v
            einstellungen[gruppe] = werte
        return dict(format="skadis-projekt", version=1, anordnung=self._daten(), einstellungen=einstellungen)

    def projekt_speichern(self):
        pfad, _ = QtWidgets.QFileDialog.getSaveFileName(self, T("Projekt speichern"), self._ordner("projekt.skadis"),
                                                        T("Skadis-Projekt (*.skadis)"))
        if not pfad:
            return
        try:
            daten = self.projekt_daten()
            with open(pfad, "w", encoding="utf-8") as f:
                json.dump(daten, f, ensure_ascii=False, indent=1)
        except Exception as e:  # noqa: BLE001
            QtWidgets.QMessageBox.warning(self, T("Fehler"), str(e))
            return
        self.settings.setValue("ordner", os.path.dirname(pfad))
        self.statusBar().showMessage(T("Projekt gespeichert: ") + pfad, 10000)

    def projekt_laden(self):
        pfad, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, T("Projekt laden"), self._ordner(""),
            T("Skadis-Projekt (*.skadis)") + ";;" + T("Skadis-Anordnung (*.json)"))
        if not pfad:
            return
        try:
            with open(pfad, encoding="utf-8") as f:
                d = json.load(f)
            if d.get("format") == "skadis-anordnung":       # nur Anordnung, ohne Einstellungen
                self._aus_daten(d)
            else:
                self.projekt_anwenden(d)
        except Exception as e:  # noqa: BLE001
            QtWidgets.QMessageBox.warning(self, T("Fehler"), str(e))
            return
        self.settings.setValue("ordner", os.path.dirname(pfad))
        self.statusBar().showMessage(T("Projekt geladen: ") + pfad, 10000)
        self.ansicht_vorne()

    def projekt_anwenden(self, d):
        if d.get("format") != "skadis-projekt" or not isinstance(d.get("einstellungen"), dict):
            raise ValueError(T("Kein Skadis-Projekt"))
        # offene Nebenfenster schließen: sie schreiben dabei ihren Stand – danach wird er überschrieben
        offen = []
        if self.editor is not None:
            offen.append(self.editor_oeffnen if self.editor.isVisible() else None)
            self.editor.close()
            self.editor = None
        for attr, oeffnen in (("zeichner", self.zeichner_oeffnen), ("planer", self.planer_oeffnen)):
            fenster = getattr(self, attr)
            if fenster is not None:
                offen.append(oeffnen if fenster.isVisible() else None)
                fenster.close()
                fenster.deleteLater()
                setattr(self, attr, None)       # wird mit den geladenen Einstellungen neu aufgebaut
        for gruppe in PROJEKT_GRUPPEN:
            werte = d["einstellungen"].get(gruppe)
            if not isinstance(werte, dict):
                continue
            s = QtCore.QSettings("SkadisGenerator", gruppe)
            if gruppe == "Farben":                       # Profile zusammenführen, eigene vorhandene bleiben
                try:
                    profile = json.loads(s.value("profile", "{}") or "{}")
                    profile.update(json.loads(werte.get("profile", "{}") or "{}"))
                except (TypeError, ValueError):
                    profile = None
                if profile is not None:
                    s.setValue("profile", json.dumps(profile))
                if werte.get("aktiv"):
                    s.setValue("aktiv", werte["aktiv"])
                continue
            for k in s.allKeys():                       # was das Projekt nicht kennt: Standard
                if k not in werte and (gruppe, k) not in PROJEKT_OHNE:
                    s.remove(k)
            for k, v in werte.items():
                if (gruppe, k) not in PROJEKT_OHNE:
                    s.setValue(k, v)
            s.sync()
        self.befestigung.setChecked(self.settings.value("befestigung", "false") == "true")
        self._aus_daten(d.get("anordnung") or dict(format="skadis-anordnung"))
        farben._melden()                                 # Farb-Cache leeren, Ansichten neu einfärben
        for oeffnen in offen:
            if oeffnen is not None:
                oeffnen()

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
        n_verb = sum(len(self.sichtbare_pts(t)) for t in self.teile if t.variante is not None and not t.fehler
                     and "fehler" not in self.varianten.get(t.variante, {"fehler": 1}))   # ohne Stoßkanten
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

    def teil_exportieren(self):
        """Nur das gewählte Teil: Unterteil + Deckel als STEP (Dateiname frei wählbar)."""
        t = self.gewaehlt
        if t is None or t not in self.teile:
            QtWidgets.QMessageBox.information(self, T("Gewähltes Teil als STEP"), T(
                "Erst ein Teil anklicken (in der Ansicht oder in der Teileliste)."))
            return
        d = self.varianten.get(t.variante) if t.variante is not None else None
        if t.variante in self.angefragt or d is None:
            QtWidgets.QMessageBox.information(self, T("Gewähltes Teil als STEP"), T(
                "Das Teil wird noch berechnet – bitte kurz warten."))
            return
        if t.fehler or "fehler" in d:
            QtWidgets.QMessageBox.warning(self, T("Gewähltes Teil als STEP"), T(
                "Dieses Teil lässt sich so nicht erzeugen:") + "\n" + str(t.fehler or d.get("fehler")))
            return
        k = t.variante
        name = teil_name(t.params, *k[1:])
        pfad, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, T("Gewähltes Teil als STEP"), self._ordner(name + ".step"), "STEP (*.step)")
        if not pfad:
            return
        ordner, datei = os.path.split(pfad)
        basis = os.path.splitext(datei)[0]
        for endung in ("_unterteil", "_deckel"):             # „…_unterteil.step“ gewählt: Endung nicht doppeln
            if basis.endswith(endung):
                basis = basis[:-len(endung)]
        self.settings.setValue("ordner", ordner)
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            with skadis.CAD_LOCK:
                u, dk, pts, dims = bauteil(t.params, k[1], k[2])
                dateien = list(skadis.export(u, dk, basis, ordner, dims))
        except Exception as e:  # noqa: BLE001
            QtWidgets.QApplication.restoreOverrideCursor()
            QtWidgets.QMessageBox.critical(self, T("Export fehlgeschlagen"), str(e))
            return
        QtWidgets.QApplication.restoreOverrideCursor()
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
                    pts = self.sichtbare_pts(t)                   # ohne Verbinder auf Stoßkanten
                    k = (t.variante, tuple(pts))
                    if k not in koerper:
                        p, (_, hx, hy) = t.params, t.variante
                        u, dk, _, _ = bauteil(p, hx, hy)
                        koerper[k] = (u, dk, skadis.verbinder(pts, p["platte"]) if pts else None,
                                      skadis.abdeckung(pts, p["platte"]) if pts else None)
                    u, dk, v, a = koerper[k]
                    loc = cq.Location(cq.Vector(t.x, t.y, 0))
                    fu = farben.f(farben.unterteil_key(t.params["art"]))
                    asm.add(u, name=f"Teil_{i + 1}_Unterteil", loc=loc, color=cq.Color(*fu))
                    asm.add(dk, name=f"Teil_{i + 1}_Deckel", loc=loc, color=cq.Color(*farben.f(farben.deckel_key(t.params["art"]))))
                    if v is not None:
                        asm.add(v, name=f"Teil_{i + 1}_Verbinder", loc=loc, color=cq.Color(*farben.f("verbinder")))
                        asm.add(a, name=f"Teil_{i + 1}_Verriegelung", loc=loc,
                                color=cq.Color(*farben.f("abdeckung")))
                if self.step_platte.isChecked():
                    fortschritt.setLabelText(T("Lochplatte wird erzeugt …"))
                    fortschritt.setValue(len(self.teile))
                    QtWidgets.QApplication.processEvents()
                    for name, koerper_p in verbund_cq(self.platten, self.dicke(), self.befestigung.isChecked()):
                        asm.add(koerper_p, name=name, color=cq.Color(*farben.f("platte")))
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
        """VR-Ansicht der Anordnung starten/beenden. Sie ist mit dem Fenster verbunden (vr_steuerung.py): Teile
        lassen sich in VR wählen, verschieben, drehen, neu anlegen und zeichnen."""
        if self.vr is not None and self.vr.state() != QtCore.QProcess.NotRunning:
            self._vr_beenden()
            return
        import vr_steuerung
        if getattr(self, "vr_steuerung", None) is not None:
            self.vr_steuerung.beenden()
        self.vr_steuerung = vr_steuerung.VRSteuerung(self)
        meta = dict(name="anordnung", titel=T("Skadis-Anordnung"), platte=self.zeige_platte.isChecked(),
                    platte_deckend=self.settings.value("vr_platte_deckend", "false") == "true",
                    deckel_z=0.0, ausbau=0.0, farben=farben.fuer_vr(),
                    sichtbar=dict(deckel=self.zeige_deckel.isChecked(), verbinder=self.zeige_verbinder.isChecked(),
                                  abdeckung=self.zeige_abdeckung.isChecked()))
        pfad = os.path.join(tempfile.gettempdir(), "skadis_vr_anordnung.npz")
        np.savez_compressed(pfad, meta=np.array(json.dumps(meta)))
        self.vr = QtCore.QProcess(self)
        self.vr.setProcessChannelMode(QtCore.QProcess.MergedChannels)
        self.vr.readyReadStandardOutput.connect(self._vr_ausgabe)
        self.vr.finished.connect(self._vr_ende)
        self.vr_meldung = ""
        self.vr.start(gui.sys.executable, ["-u", os.path.join(gui.HIER, "vr_ansicht.py"), pfad, "--lang", i18n.LANG,
                                           "--port", str(self.vr_steuerung.port)])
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
        if getattr(self, "vr_steuerung", None) is not None:
            self.vr_steuerung.beenden()
            self.vr_steuerung = None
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
    def _einstellungen_merken(self):
        self.settings.setValue("spalten", self.p_spalten.value())
        self.settings.setValue("zeilen", self.p_zeilen.value())
        self.settings.setValue("platten", json.dumps(self.platten))
        self.settings.setValue("befestigung", "true" if self.befestigung.isChecked() else "false")
        self.settings.setValue("letzte", json.dumps(self._daten()))

    def closeEvent(self, e):
        """Hauptfenster schließen: Teil-Editor und Zeichenfenster mit schließen, Anordnung merken."""
        if self.editor is not None:
            self.editor.close()
        if self.zeichner is not None:
            self.zeichner.close()
        if self.planer is not None:
            self.planer.close()
        self._vr_beenden()
        self._einstellungen_merken()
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
