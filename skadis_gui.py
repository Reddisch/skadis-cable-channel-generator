"""
Grafische Oberfläche für den Skadis-Generator (skadis.py).

Hauptfenster beim Start ist die Anordnung auf der Lochplatte (anordnung.py). Diese Datei enthält den
Teil-Editor (Klasse Hauptfenster): ein einzelnes Teil einstellen, ansehen, exportieren und mit
„Zur Anordnung hinzufügen“ auf die Platte setzen.

Links: Parameter, rechts: 3D-Vorschau
  linke Maustaste  = drehen        mittlere Taste / Shift+links = verschieben
  Mausrad / rechts = zoomen        Ansichts-Knöpfe über der Vorschau

Start:  .venv\\Scripts\\pythonw.exe skadis_gui.py   (oder Skadis_Generator.bat)
"""

import json
import os
import subprocess
import sys
import tempfile
import traceback

import numpy as np
from PySide6 import QtCore, QtWidgets

import vtkmodules.qt
vtkmodules.qt.PyQtImpl = "PySide6"
from vtkmodules.qt.QVTKRenderWindowInteractor import QVTKRenderWindowInteractor  # noqa: E402
import vtkmodules.vtkRenderingOpenGL2  # noqa: E402,F401  (OpenGL-Backend registrieren)
import vtkmodules.vtkInteractionStyle  # noqa: E402,F401
from vtkmodules.vtkCommonCore import vtkPoints  # noqa: E402
from vtkmodules.vtkCommonDataModel import vtkCellArray, vtkPolyData  # noqa: E402
from vtkmodules.vtkFiltersCore import vtkFeatureEdges, vtkPolyDataNormals  # noqa: E402
from vtkmodules.vtkInteractionStyle import vtkInteractorStyleTrackballCamera  # noqa: E402
from vtkmodules.vtkInteractionWidgets import vtkOrientationMarkerWidget  # noqa: E402
from vtkmodules.vtkRenderingAnnotation import vtkAxesActor  # noqa: E402
from vtkmodules.vtkRenderingCore import vtkActor, vtkMapper, vtkPolyDataMapper, vtkRenderer  # noqa: E402
from vtkmodules.util.numpy_support import numpy_to_vtk, numpy_to_vtkIdTypeArray  # noqa: E402

import cadquery as cq  # noqa: E402
import farben  # noqa: E402
import i18n  # noqa: E402
import skadis  # noqa: E402
from i18n import T  # noqa: E402

HIER = os.path.dirname(os.path.abspath(__file__))

ARTEN = [("Kabelkanal (gerade)", "kanal"), ("Kanal-Winkel", "winkel"), ("Kanal-T-Stück", "t_stueck"),
         ("Kanal-Kreuzung", "kreuz"), ("Gehäuse", "gehaeuse")]
ART_NAME = {a: t for t, a in ARTEN}
RICHTUNG_TEXTE = {
    "kanal": [("vertikal (Kabel laufen senkrecht)", "vertikal"),
              ("horizontal (Kabel laufen waagerecht)", "horizontal")],
    "winkel": [("┌  unten + rechts", "unten_rechts"), ("┐  unten + links", "unten_links"),
               ("└  oben + rechts", "oben_rechts"), ("┘  oben + links", "oben_links")],
    "t_stueck": [("┬  nach unten", "unten"), ("┴  nach oben", "oben"),
                 ("├  nach rechts", "rechts"), ("┤  nach links", "links")],
    "kreuz": [("┼  alle vier Seiten offen", None)],
    "gehaeuse": [("–", None)],
}

FARBE_BAURAUM = (0.55, 0.85, 0.55)

SCHALTER_STIL = ("QPushButton { padding: 3px 12px; }"
                 "QPushButton:checked { background: #3d7cc9; color: white; border: 1px solid #2c5f9e;"
                 " border-radius: 3px; }")


def anzeige_schalter(text):
    """Umschaltknopf zum Ein-/Ausblenden (blau = sichtbar). Gleiche Schnittstelle wie eine QCheckBox."""
    b = QtWidgets.QPushButton(T(text))
    b.setCheckable(True)
    b.setChecked(True)
    b.setStyleSheet(SCHALTER_STIL)
    b.setToolTip(T("Ein-/ausblenden (blau = sichtbar)"))
    return b


def anzeige_leiste(knoepfe):
    """Zeile „Anzeigen:“ mit den Umschaltknöpfen über der 3D-Ansicht."""
    zeile = QtWidgets.QHBoxLayout()
    zeile.addWidget(QtWidgets.QLabel(T("Anzeigen:")))
    for b in knoepfe:
        zeile.addWidget(b)
    zeile.addStretch(1)
    return zeile


# --------------------------------------------------------------------------------------
# Geometrie -> Dreiecksnetz
# --------------------------------------------------------------------------------------
def netz(wp, tol=0.05):
    v, t = wp.val().tessellate(tol, 0.3)
    return np.array([(p.x, p.y, p.z) for p in v], dtype=np.float64), np.array(t, dtype=np.int64)


PLATTE_ABSTAND = 0.2   # mm – nur Anzeige: Lochplatte so weit hinter die Rückwand gesetzt. Liegen beide Flächen
                       # exakt in z = 0, kann die Grafikkarte nicht entscheiden, welche vorne ist (Z-Fighting -> Flackern).


def skadis_platte(pts, B, H, SKADIS_DICKE):
    """Ausschnitt der Skadis-Lochplatte hinter dem Teil, Raster passend zu den Langlöchern (nur zur Anzeige)."""
    rand = 30.0
    x_a, x_e, y_a, y_e = -rand, B + rand, -rand, H + rand
    platte = cq.Workplane("XY").box(x_e - x_a, y_e - y_a, SKADIS_DICKE, centered=False).translate(
        (x_a, y_a, -SKADIS_DICKE - PLATTE_ABSTAND))
    if pts:
        x0, y0 = pts[0]
        r = skadis.RASTER
        loecher = []
        i_a, i_e = int((x_a - x0) // r) - 1, int((x_e - x0) // r) + 2
        j_a, j_e = int((y_a - y0) // r) - 1, int((y_e - y0) // r) + 2
        for i in range(i_a, i_e):
            for j in range(j_a, j_e):
                if (i + j) % 2:
                    continue
                x, y = x0 + i * r, y0 + j * r
                if x_a + 5 < x < x_e - 5 and y_a + 10 < y < y_e - 10:
                    loecher.append((x, y))
        if loecher:
            platte = platte.cut(
                cq.Workplane("XY").workplane(offset=-SKADIS_DICKE - 1).pushPoints(loecher)
                .slot2D(skadis.LOCH_L, skadis.LOCH_B, angle=90).extrude(SKADIS_DICKE + 2))
    return platte


def polydata(v, t):
    punkte = vtkPoints()
    punkte.SetData(numpy_to_vtk(v, deep=True))
    zellen = vtkCellArray()
    ids = np.hstack([np.full((len(t), 1), 3, dtype=np.int64), t]).ravel()
    zellen.SetCells(len(t), numpy_to_vtkIdTypeArray(ids, deep=True))
    pd = vtkPolyData()
    pd.SetPoints(punkte)
    pd.SetPolys(zellen)
    return pd


def actors(v, t, farbe, opacity=1.0, kanten=True):
    """Fläche (geglättet nur innerhalb Rundungen) + dunkle Kantenlinien."""
    pd = polydata(v, t)
    normalen = vtkPolyDataNormals()
    normalen.SetInputData(pd)
    normalen.SetFeatureAngle(35)
    normalen.SplittingOn()
    normalen.ConsistencyOn()
    m = vtkPolyDataMapper()
    m.SetInputConnection(normalen.GetOutputPort())
    a = vtkActor()
    a.SetMapper(m)
    p = a.GetProperty()
    p.SetColor(*farbe)
    p.SetOpacity(opacity)
    p.SetSpecular(0.25)
    p.SetSpecularPower(25)
    result = [a]
    if kanten:
        fe = vtkFeatureEdges()
        fe.SetInputData(pd)
        fe.BoundaryEdgesOff()
        fe.FeatureEdgesOn()
        fe.SetFeatureAngle(35)
        fe.ManifoldEdgesOff()
        fe.NonManifoldEdgesOff()
        em = vtkPolyDataMapper()
        em.SetInputConnection(fe.GetOutputPort())
        em.ScalarVisibilityOff()
        e = vtkActor()
        e.SetMapper(em)
        e.GetProperty().SetColor(0.12, 0.12, 0.14)
        e.GetProperty().SetLineWidth(1.2)
        e.GetProperty().SetOpacity(opacity)
        result.append(e)
    return result


def kanonischer_versatz(vx, vy):
    """Gleichwertige Verschiebungen zusammenfassen (ganze Spalte = ganze Zeile, zwei Zeilen = Standard) und die
    kürzeste wählen; ist die gewünschte selbst schon die kürzeste, bleibt sie (Anzeige wie geklickt)."""
    ziel = skadis.loch_versatz(vx, vy)
    if ziel == (0.0, 0.0):
        return 0.0, 0.0
    kand = [(float(a), float(b)) for a in range(-20, 21, 10) for b in range(-30, 31, 10)
            if skadis.loch_versatz(a, b) == ziel]
    if not kand:        # krumme Werte (nur per Hand in den Einstellungen möglich)
        return vx, vy
    laenge = lambda c: (abs(c[0]) + abs(c[1]), abs(c[0]))   # noqa: E731
    best = min(kand, key=laenge)
    return (vx, vy) if laenge((vx, vy))[0] <= laenge(best)[0] else best


def lage_beschreibung(vx, vy):
    """Verschiebung (mm) als Text, z.B. „→ ½ Spalte, ↓ 1 Zeile“ (leer = Standardlage)."""
    teile = []
    if vx:
        teile.append(f"{'→' if vx > 0 else '←'} {raster_bruch(vx)} {T('Spalte' if abs(vx) <= 20 else 'Spalten')}")
    if vy:
        teile.append(f"{'↑' if vy > 0 else '↓'} {raster_bruch(vy)} {T('Zeile' if abs(vy) <= 20 else 'Zeilen')}")
    return ", ".join(teile)


def raster_bruch(v):
    """mm -> Spalten/Zeilen als Text: 10 -> ½, 20 -> 1, 30 -> 1½."""
    n = abs(v) / skadis.RASTER
    ganz, halb = int(n), abs(n - int(n) - 0.5) < 1e-6
    if abs(n - round(n * 2) / 2) > 1e-6:
        return i18n.zahl(f"{n:g}")
    return (str(ganz) if ganz else "") + ("½" if halb else "") or "0"


# --------------------------------------------------------------------------------------
# Berechnung im Hintergrund
# --------------------------------------------------------------------------------------
class Rechner(QtCore.QThread):
    fertig = QtCore.Signal(int, object)
    fehler = QtCore.Signal(int, str)

    def __init__(self, nr, params, mit_platte):
        super().__init__()
        self.nr, self.params, self.mit_platte = nr, params, mit_platte

    def run(self):
        try:
            with skadis.CAD_LOCK:
                u, d, pts, dims = skadis.bauteil(**self.params)
                erg = dict(params=self.params, unterteil=u, deckel=d, pts=pts, dims=dims,
                           netz_u=netz(u), netz_d=netz(d), netz_p=None, netz_v=None, netz_a=None)
                v = skadis.verbinder(pts, self.params["platte"])
                if v is not None:
                    erg["netz_v"] = netz(skadis.verbinder([(0.0, 0.0)], self.params["platte"]))   # ein Verbinder, Mitte 0,0
                    erg["netz_a"] = netz(skadis.abdeckung(pts, self.params["platte"]))
                if self.mit_platte:
                    erg["netz_p"] = netz(skadis_platte(pts, dims[0], dims[1], self.params["platte"]), tol=0.2)
                pl = skadis.platine_normal(self.params.get("platine")) if self.params["art"] == "gehaeuse" else None
                erg["netz_pl"] = erg["netz_raum"] = None
                erg["entfallen"] = 0
                if pl:
                    lp, raum = skadis.platine_koerper(pl, dims[0], dims[1], self.params["boden"])
                    erg["netz_pl"] = netz(lp)
                    erg["netz_raum"] = netz(raum) if raum is not None else None
                    alle, _ = skadis.verbinder_lagen("gehaeuse", self.params["spalten"], self.params["hoehe"], None,
                                                     self.params["versatz_x"], self.params["versatz_y"])
                    erg["entfallen"] = len(alle) - len(pts)
            self.fertig.emit(self.nr, erg)
        except skadis.ParameterFehler as e:
            self.fehler.emit(self.nr, str(e))
        except Exception:  # noqa: BLE001 – Fehler in der Oberfläche anzeigen statt abstürzen
            self.fehler.emit(self.nr, T("Geometrie konnte nicht erzeugt werden:\n") + traceback.format_exc(limit=3))


# --------------------------------------------------------------------------------------
# Kabelöffnungen-Tabelle
# --------------------------------------------------------------------------------------
class KabelTabelle(QtWidgets.QWidget):
    geaendert = QtCore.Signal()
    WAENDE = ["unten", "oben", "links", "rechts"]
    ERSATZ = {"links": "unten", "rechts": "oben", "unten": "links", "oben": "rechts"}

    def __init__(self):
        super().__init__()
        self.waende = list(self.WAENDE)
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.tab = QtWidgets.QTableWidget(0, 4)
        self.tab.setHorizontalHeaderLabels([T("Wand"), T("Breite"), T("Höhe"), T("Position")])
        self.tab.verticalHeader().setVisible(False)
        self.tab.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.Stretch)
        self.tab.setMinimumHeight(110)
        self.tab.setToolTip(T("Öffnung in der Wand, direkt an der Rückwand (Lochplatten-Seite).\n"
                              "Position = Mitte der Öffnung entlang der Wand, gemessen von links bzw. unten."))
        lay.addWidget(self.tab)
        knoepfe = QtWidgets.QHBoxLayout()
        plus = QtWidgets.QPushButton(T("+ Öffnung"))
        minus = QtWidgets.QPushButton(T("– entfernen"))
        plus.clicked.connect(lambda: self.neu())
        minus.clicked.connect(self.entfernen)
        knoepfe.addWidget(plus)
        knoepfe.addWidget(minus)
        lay.addLayout(knoepfe)

    def _spin(self, wert, mini, maxi, mitte=False):
        s = QtWidgets.QDoubleSpinBox()
        s.setRange(mini, maxi)
        s.setDecimals(1)
        s.setSuffix(" mm")
        if mitte:
            s.setSpecialValueText(T("Mitte"))
        s.setValue(wert)
        s.valueChanged.connect(self.geaendert)
        return s

    def neu(self, wand="unten", b=14.0, h=8.0, pos=0.0):
        r = self.tab.rowCount()
        self.tab.insertRow(r)
        cb = QtWidgets.QComboBox()
        self._waende_fuellen(cb, wand if wand in self.waende else self.ERSATZ[wand])
        cb.currentIndexChanged.connect(self.geaendert)
        self.tab.setCellWidget(r, 0, cb)
        self.tab.setCellWidget(r, 1, self._spin(b, 2, 500))
        self.tab.setCellWidget(r, 2, self._spin(h, 2, 200))
        self.tab.setCellWidget(r, 3, self._spin(pos, 0, 1000, mitte=True))
        self.geaendert.emit()

    def _waende_fuellen(self, cb, auswahl):
        cb.clear()
        for w in self.waende:
            cb.addItem(T(w), w)
        cb.setCurrentIndex(max(0, cb.findData(auswahl)))

    def set_laengen(self, B, H):
        """Position auf die Länge der jeweiligen Wand begrenzen."""
        self.laengen = (B, H)
        for r in range(self.tab.rowCount()):
            wand = self.tab.cellWidget(r, 0).currentData()
            pos = self.tab.cellWidget(r, 3)
            pos.blockSignals(True)
            pos.setMaximum(B if wand in ("unten", "oben") else H)
            pos.blockSignals(False)

    def set_waende(self, waende):
        """Nur vorhandene Wände anbieten; Öffnungen an fehlenden Wänden auf die passende Wand umsetzen."""
        if waende == self.waende:
            return
        self.waende = list(waende)
        for r in range(self.tab.rowCount()):
            cb = self.tab.cellWidget(r, 0)
            alt = cb.currentData()
            cb.blockSignals(True)
            self._waende_fuellen(cb, alt if alt in self.waende else
                                 (self.ERSATZ.get(alt) if self.ERSATZ.get(alt) in self.waende else self.waende[0]))
            cb.blockSignals(False)
        if self.tab.rowCount():
            self.geaendert.emit()

    def entfernen(self):
        r = self.tab.currentRow()
        if r < 0:
            r = self.tab.rowCount() - 1
        if r >= 0:
            self.tab.removeRow(r)
            self.geaendert.emit()

    def werte(self):
        out = []
        for r in range(self.tab.rowCount()):
            wand = self.tab.cellWidget(r, 0).currentData()
            b = self.tab.cellWidget(r, 1).value()
            h = self.tab.cellWidget(r, 2).value()
            pos = self.tab.cellWidget(r, 3).value()
            out.append((wand, b, h, pos))
        return out

    def specs(self):
        return [f"{w}:{b:g}x{h:g}" + (f"@{p:g}" if p > 0 else "") for w, b, h, p in self.werte()]


class RadSperre(QtCore.QObject):
    """Mausrad ändert keine Werte in Eingabefeldern, Auswahllisten und Schiebereglern (sonst verstellt man sie
    versehentlich beim Scrollen durchs Menü). Das Rad scrollt stattdessen den umgebenden Bereich weiter.
    Gilt für alle Fenster der Anwendung (auch die Anordnung)."""
    GESPERRT = (QtWidgets.QAbstractSpinBox, QtWidgets.QComboBox, QtWidgets.QAbstractSlider)

    def eventFilter(self, obj, ev):
        if ev.type() == QtCore.QEvent.Wheel and isinstance(obj, self.GESPERRT) \
                and not isinstance(obj, QtWidgets.QScrollBar):
            # nächster umgebender Bereich, der wirklich scrollen kann (Tabelle ohne Bildlauf -> Menü)
            w = obj.parentWidget()
            while w is not None and not (isinstance(w, QtWidgets.QAbstractScrollArea)
                                         and w.verticalScrollBar().maximum() > 0):
                w = w.parentWidget()
            if w is not None:
                QtWidgets.QApplication.sendEvent(w.verticalScrollBar(), ev)
            return True
        return False


KEINE_PLATINE = ""        # Eintrag „Keine Platine“ in der Vorlagen-Auswahl


class PlatinenGruppe(QtWidgets.QGroupBox):
    """Gruppe „Platine“: der erste Eintrag der Vorlagen-Auswahl heißt „Keine Platine“. Nach außen verhält sich die
    Gruppe wie eine ankreuzbare QGroupBox (isChecked / setChecked / toggled) – an = eine Vorlage ist gewählt.
    Ohne Platine sind die übrigen Felder gesperrt."""

    def einrichten(self, vorlage, form):
        """vorlage: Auswahl mit den Platinen-Vorlagen (schon gefüllt), form: ihr QFormLayout."""
        self.vorlage_wahl, self.form = vorlage, form
        aktuell = vorlage.currentData()
        self._letzte = aktuell if aktuell in skadis.PLATINEN else skadis.PLATINE_STANDARD["vorlage"]
        vorlage.insertItem(0, T("Keine Platine"), KEINE_PLATINE)
        vorlage.insertSeparator(1)
        self._an = self.isChecked()
        vorlage.currentIndexChanged.connect(self._gewechselt)
        self._felder()

    def isChecked(self):  # noqa: N802 – Qt-Name
        return getattr(self, "vorlage_wahl", None) is not None and self.vorlage_wahl.currentData() in skadis.PLATINEN

    def setChecked(self, an):  # noqa: N802 – Qt-Name
        if bool(an) == self.isChecked():
            return
        w = self.vorlage_wahl
        w.setCurrentIndex(max(0, w.findData(self._letzte)) if an else 0)

    def vorlage(self):
        """Gewählte Vorlage – ohne Platine die zuletzt gewählte (zum Merken in den Einstellungen)."""
        key = self.vorlage_wahl.currentData()
        return key if key in skadis.PLATINEN else self._letzte

    def _gewechselt(self, *_):
        key = self.vorlage_wahl.currentData()
        if key in skadis.PLATINEN:
            self._letzte = key
        self._felder()
        an = self.isChecked()
        if an != self._an:
            self._an = an
            self.toggled.emit(an)

    def _felder(self):
        an = self.isChecked()
        f = self.form
        for r in range(f.rowCount()):
            for rolle in (QtWidgets.QFormLayout.LabelRole, QtWidgets.QFormLayout.FieldRole,
                          QtWidgets.QFormLayout.SpanningRole):
                it = f.itemAt(r, rolle)
                w = it.widget() if it is not None else None
                if w is not None and w is not self.vorlage_wahl and f.labelForField(self.vorlage_wahl) is not w:
                    w.setEnabled(an)


# --------------------------------------------------------------------------------------
# Hauptfenster
# --------------------------------------------------------------------------------------
class Hauptfenster(QtWidgets.QMainWindow):
    """Teil-Editor. Wird beim Schließen ganz abgebaut (ein nur verstecktes VTK-Fenster verliert unter Windows
    beim erneuten Anzeigen sein Grafik-Handle); die Einstellungen werden gespeichert und beim nächsten Öffnen
    wieder geladen."""
    def __init__(self, anordnung=None):
        super().__init__()
        self.anordnung = anordnung
        self.setAttribute(QtCore.Qt.WA_DeleteOnClose)
        self.setWindowTitle(T("Teil-Editor"))
        self.resize(1400, 860)
        self.settings = QtCore.QSettings("SkadisGenerator", "GUI")
        farben.melder.geaendert.connect(self._farben_neu)

        self.nr = 0
        self.rechner = None
        self.erneut = False
        self.ergebnis = None
        self.actors = {"u": [], "d": [], "p": [], "v": [], "a": [], "pl": [], "raum": []}
        self.kamera_gesetzt = False

        self.timer = QtCore.QTimer(self, singleShot=True, interval=450)
        self.timer.timeout.connect(self.berechnen)

        split = QtWidgets.QSplitter()
        split.addWidget(self._parameter_bereich())
        split.addWidget(self._vorschau_bereich())
        split.setStretchFactor(1, 1)
        split.setCollapsible(0, False)
        self.split = split
        self._links_anpassen()
        self.setCentralWidget(split)
        self.statusBar().showMessage(T("Bereit"))

        self._laden()
        self._abzweig_felder()
        self._waende_aktualisieren()
        self._platte_geaendert()
        self._geaendert()
        self.timer.stop()
        self.berechnen()

    # ---------------- Parameter ----------------
    def _parameter_bereich(self):
        w = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(w)

        self.info = QtWidgets.QLabel()
        self.info.setWordWrap(True)
        self.info.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        self.info.setStyleSheet("padding: 6px; border: 1px solid #555; border-radius: 4px;")
        lay.addWidget(self.info)
        self.hinzu_knopf = QtWidgets.QPushButton(T("Zur Anordnung hinzufügen"))
        self.hinzu_knopf.setMinimumHeight(36)
        self.hinzu_knopf.setToolTip(T("Setzt das eingestellte Teil auf einen freien Platz der Lochplatte im "
                                      "Hauptfenster."))
        self.hinzu_knopf.clicked.connect(self.zur_anordnung)
        self.hinzu_knopf.setVisible(self.anordnung is not None)
        lay.addWidget(self.hinzu_knopf)

        g = QtWidgets.QGroupBox(T("Bauteil"))
        f = QtWidgets.QFormLayout(g)
        self.art = QtWidgets.QComboBox()
        for text, art in ARTEN:
            self.art.addItem(T(text), art)
        self.richtung = QtWidgets.QComboBox()
        self._richtungen_fuellen()
        self.spalten = QtWidgets.QSpinBox()
        self.spalten.setRange(1, 40)
        self.spalten.setValue(2)
        self.breite_info = QtWidgets.QLabel()
        self.hoehe = self._dspin(100, 20, 2000, 20, T("Höhe an der Wand. Vielfache von 20 mm lassen sich lückenlos stapeln."))
        self.tiefe = self._dspin(25, 10, 300, 1, T("Aufbautiefe ohne Deckel (inkl. Rückwand)"))
        self.boden = self._dspin(3, 1, 10, 0.5, T("Stärke der Rückwand. An den Verbindern wird sie per runder Mulde"
                                                  " auf die Klemmdicke des Verbinders gedünnt (Platz zum Drehen)."))
        self.platte = self._dspin(skadis.PLATTE, 3, 6.5, 0.1, T("Dicke der Skadis-Lochplatte. Klemmdicke = Steg 6,8 mm − Platte − 0,1 mm"))
        self.platte.setDecimals(2)
        self.boden.setDecimals(2)
        self.lueftung = QtWidgets.QCheckBox(T("Lüftungsschlitze im Deckel"))
        self.angeschnitten = QtWidgets.QCheckBox(T("Angeschnittene Langlöcher an offenen Enden"))
        self.angeschnitten.setToolTip(T("Auch Langlöcher an offenen Enden/Ausgängen, die nicht vollständig ins Teil "
                                        "passen.\nZwei aneinandergesetzte Teile ergänzen sich dort zu einem ganzen "
                                        "Langloch.\nHier sitzt kein Verbinder; sie werden mit exportiert."))
        # Lage auf der Lochplatte: Verschiebung des Teils in mm (+ = rechts / oben), Schritt 20 oder 10 mm.
        # Nachbarspalten im Skadis-Raster sind um eine Zeile versetzt -> ganze Spalte = ganze Zeile.
        self.versatz = (0.0, 0.0)
        lage = QtWidgets.QHBoxLayout()
        lage.setSpacing(2)
        tip = T("Teil auf der Lochplatte verschieben (ganze oder halbe Spalten/Zeilen) – die Langlöcher wandern im\n"
                "Teil entsprechend mit. Im Skadis-Raster sind Nachbarspalten um eine Zeile versetzt: eine ganze\n"
                "Spalte ergibt dasselbe Teil wie eine ganze Zeile.")
        for pfeil, tt, dx, dy in ((QtCore.Qt.LeftArrow, "nach links", -1, 0), (QtCore.Qt.RightArrow, "nach rechts", 1, 0),
                                  (QtCore.Qt.UpArrow, "nach oben", 0, 1), (QtCore.Qt.DownArrow, "nach unten", 0, -1)):
            b = QtWidgets.QToolButton()
            b.setArrowType(pfeil)       # einheitlich große Pfeile (Schriftzeichen ◀▶ sind je nach Schrift winzig)
            b.setToolTip(T(tt) + "\n\n" + tip)
            b.clicked.connect(lambda _=False, dx=dx, dy=dy: self._verschieben(dx, dy))
            lage.addWidget(b)
        self.schritt = QtWidgets.QComboBox()
        self.schritt.addItem(T("ganze Spalte/Zeile"), 20.0)
        self.schritt.addItem(T("halbe Spalte/Zeile"), 10.0)
        self.schritt.setToolTip(T("Schrittweite der Pfeilknöpfe"))
        lage.addSpacing(4)
        lage.addWidget(self.schritt, 1)
        zurueck = QtWidgets.QToolButton()
        zurueck.setText("↺")
        zurueck.setToolTip(T("Verschiebung zurücksetzen"))
        zurueck.clicked.connect(lambda: self._verschieben(0, 0, neu=True))
        lage.addWidget(zurueck)
        self.lage_info = QtWidgets.QLabel()
        self.lage_info.setToolTip(tip)
        self._lage_text()
        self.abgang_v = self._dspin(20, 0, 1000, 20, T("Länge der senkrechten Abgänge (nach oben/unten), gemessen ab "
                                    "Ober-/Unterkante des waagerechten Abgangs.\nVielfache von 20 mm: der nächste Kanal "
                                    "schließt im Skadis-Raster an."))
        self.abgang_h = self._dspin(20, 0, 1000, 20, T("Länge der waagerechten Abgänge (nach links/rechts), gemessen ab "
                                    "der Rasterkante des senkrechten Abgangs (ohne Seitenwand-Zugabe).\nVielfache von "
                                    "20 mm: der nächste Kanal schließt im Skadis-Raster an."))
        # Maße in der Wandebene wahlweise im Skadis-Raster (Zeilen/Spalten à 20 mm) oder in mm
        self.raster = QtWidgets.QCheckBox(T("Maße im Skadis-Raster (Zeilen / Spalten à 20 mm)"))
        self.raster.setToolTip(T("Höhe und Länge der Abgänge in Zeilen bzw. Spalten statt in mm.\n"
                                 "Tiefe, Rückwand und Kabelöffnungen bleiben in mm."))
        self._raster_felder = {self.hoehe: ("Zeilen", 20, 2000), self.abgang_v: ("Zeilen", 0, 1000),
                               self.abgang_h: ("Spalten", 0, 1000)}
        self._raster_aktiv = False
        self.raster.setChecked(True)
        self._einheit_anwenden()
        self.form = f
        f.addRow(self.raster)
        f.addRow(T("Art:"), self.art)
        self.richtung_label = QtWidgets.QLabel(T("Kabelrichtung:"))
        f.addRow(self.richtung_label, self.richtung)
        self.spalten_label = QtWidgets.QLabel(T("Spalten (je 20 mm):"))
        f.addRow(self.spalten_label, self.spalten)
        f.addRow("", self.breite_info)
        self.hoehe_label = QtWidgets.QLabel(T("Höhe:"))
        f.addRow(self.hoehe_label, self.hoehe)
        f.addRow(T("Länge senkr. Abgänge:"), self.abgang_v)
        f.addRow(T("Länge waagr. Abgänge:"), self.abgang_h)
        f.addRow(T("Tiefe:"), self.tiefe)
        f.addRow(T("Rückwand:"), self.boden)
        f.addRow(T("Skadis-Platte:"), self.platte)
        std = QtWidgets.QPushButton(T("Standardwerte"))
        std.setToolTip(T("Tiefe 25 mm, Rückwand 2 mm, Skadis-Platte 5 mm"))
        std.clicked.connect(self._standardwerte)
        f.addRow("", std)
        f.addRow(T("Lage auf der Platte:"), lage)
        f.addRow("", self.lage_info)
        f.addRow("", self.lueftung)
        f.addRow("", self.angeschnitten)
        lay.addWidget(g)

        g2 = QtWidgets.QGroupBox(T("Kabelöffnungen"))
        l2 = QtWidgets.QVBoxLayout(g2)
        self.kabel = KabelTabelle()
        l2.addWidget(self.kabel)
        lay.addWidget(g2)
        lay.addWidget(self._platine_gruppe())

        g3 = QtWidgets.QGroupBox(T("Ansicht"))
        f3 = QtWidgets.QFormLayout(g3)
        # Ein-/Ausblenden: Knöpfe über der 3D-Ansicht (siehe _vorschau_bereich)
        self.zeige_deckel = anzeige_schalter("Deckel")
        self.zeige_verbinder = anzeige_schalter("Verbinder")
        self.zeige_abdeckung = anzeige_schalter("Verriegelung")
        self.zeige_platte = anzeige_schalter("Lochplatte")
        self.zeige_platine = anzeige_schalter("Platine + Bauraum")
        self.explosion = QtWidgets.QSlider(QtCore.Qt.Horizontal)
        self.explosion.setRange(0, 80)
        self.explosion.setValue(25)
        # Verbinder / Abdeckung aus der Einbaulage nach vorn (von der Lochplatte weg) herausfahren
        self.hub_verbinder = QtWidgets.QSlider(QtCore.Qt.Horizontal)
        self.hub_verbinder.setRange(0, 100)
        self.hub_verbinder.setToolTip(T("Erstes Viertel: Verbinder um 90° drehen (entriegeln),\n"
                                        "danach nach vorn herausziehen (bis 80 mm)"))
        self.hub_abdeckung = QtWidgets.QSlider(QtCore.Qt.Horizontal)
        self.hub_abdeckung.setRange(0, 80)
        self.hub_abdeckung.setToolTip(T("Abdeckung aus der Einbaulage nach vorn abheben (mm)"))
        f3.addRow(T("Deckel abheben:"), self.explosion)
        f3.addRow(T("Verbinder herausziehen:"), self.hub_verbinder)
        f3.addRow(T("Abdeckung abheben:"), self.hub_abdeckung)
        self.vr_knopf = QtWidgets.QPushButton(T("In VR-Brille ansehen"))
        self.vr_knopf.setToolTip(T("Aktuelle Vorschau in der VR-Brille zeigen (OpenXR: Virtual Desktop oder SteamVR).\n"
                                   "Übernimmt den momentanen Stand; nach Änderungen erneut starten."))
        self.vr_knopf.clicked.connect(self.vr_umschalten)
        f3.addRow(self.vr_knopf)
        self.vr = None
        lay.addWidget(g3)

        g4 = QtWidgets.QGroupBox(T("Export (STEP)"))
        f4 = QtWidgets.QFormLayout(g4)
        self.name = QtWidgets.QLineEdit()
        self.name.setPlaceholderText(T("automatisch"))
        ordner_zeile = QtWidgets.QHBoxLayout()
        self.ordner = QtWidgets.QLineEdit(os.path.join(HIER, "ausgabe"))
        waehlen = QtWidgets.QPushButton("…")
        waehlen.setFixedWidth(30)
        waehlen.clicked.connect(self._ordner_waehlen)
        ordner_zeile.addWidget(self.ordner)
        ordner_zeile.addWidget(waehlen)
        f4.addRow(T("Name:"), self.name)
        f4.addRow(T("Ordner:"), ordner_zeile)
        self.baugruppe = QtWidgets.QCheckBox(T("zusätzlich Baugruppe (Einbaulage, mit Verbindern)"))
        self.baugruppe.setToolTip(T("Eine STEP-Datei mit Unterteil, Deckel und Verbindern in Einbaulage – zum Prüfen "
                                    "in Fusion & Co."))
        f4.addRow(self.baugruppe)
        self.mit_verbinder = QtWidgets.QCheckBox(T("zusätzlich 1 Verbinder + 1 Verriegelung (Drucklage)"))
        self.mit_verbinder.setToolTip(T("verbinder.step und verriegelung.step – je ein Stück, Anzahl im Slicer "
                                        "einstellen"))
        f4.addRow(self.mit_verbinder)
        self.export_knopf = QtWidgets.QPushButton(T("STEP-Dateien exportieren"))
        self.export_knopf.setMinimumHeight(36)
        self.export_knopf.clicked.connect(self.exportieren)
        f4.addRow(self.export_knopf)
        lay.addWidget(g4)

        lay.addStretch(1)

        self.art.currentIndexChanged.connect(self._art_geaendert)      # zuerst: Richtungsliste passend zur Art
        for sig in (self.art.currentIndexChanged, self.richtung.currentIndexChanged, self.spalten.valueChanged,
                    self.hoehe.valueChanged, self.tiefe.valueChanged, self.boden.valueChanged, self.platte.valueChanged,
                    self.abgang_v.valueChanged, self.abgang_h.valueChanged, self.lueftung.toggled, self.kabel.geaendert,
                    self.angeschnitten.toggled):
            sig.connect(self._geaendert)
        self.raster.toggled.connect(self._einheit_anwenden)
        for sig in (self.richtung.currentIndexChanged, self.spalten.valueChanged, self.hoehe.valueChanged,
                    self.abgang_v.valueChanged, self.abgang_h.valueChanged):
            sig.connect(self._waende_aktualisieren)
        self.platte.valueChanged.connect(self._platte_geaendert)
        self.zeige_platte.toggled.connect(self._geaendert)
        self.zeige_deckel.toggled.connect(self._sichtbarkeit)
        for sig in (self.zeige_verbinder.toggled, self.zeige_abdeckung.toggled, self.zeige_platine.toggled,
                    self.explosion.valueChanged,
                    self.hub_verbinder.valueChanged, self.hub_abdeckung.valueChanged):
            sig.connect(self._sichtbarkeit)

        scroll = QtWidgets.QScrollArea()
        scroll.setWidget(w)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        self.links_scroll = scroll
        return scroll

    def _platine_gruppe(self):
        """Abstandsbolzen für eine Platine (nur Gehäuse)."""
        g = PlatinenGruppe(T("Abstandsbolzen für Platine"))
        g.setToolTip(T("Nur Gehäuse: Bolzen auf der Rückwand, auf die eine Platine geschraubt wird.\n"
                       "Verbinder, die einem Bolzen im Weg sind, entfallen (kein Langloch an dieser Stelle)."))
        self.pl_gruppe = g
        f = QtWidgets.QFormLayout(g)
        self.pl_form = f
        self.pl_vorlage = QtWidgets.QComboBox()
        for key, v in skadis.PLATINEN.items():
            self.pl_vorlage.addItem(T(v[0]), key)
        st = skadis.PLATINE_STANDARD
        self.pl_b = self._dspin(st["b"], 5, 1000, 1, T("Breite der Platine"))
        self.pl_h = self._dspin(st["h"], 5, 1000, 1, T("Höhe der Platine"))
        self.pl_lx = self._dspin(st["lx"], 1, 1000, 0.5, T("Lochabstand waagerecht (Mitte zu Mitte)"))
        self.pl_ly = self._dspin(st["ly"], 1, 1000, 0.5, T("Lochabstand senkrecht (Mitte zu Mitte)"))

        def paar(a, b):
            w = QtWidgets.QWidget()
            h = QtWidgets.QHBoxLayout(w)
            h.setContentsMargins(0, 0, 0, 0)
            h.addWidget(a, 1)
            h.addWidget(QtWidgets.QLabel("×"))
            h.addWidget(b, 1)
            return w
        self.pl_groesse = paar(self.pl_b, self.pl_h)
        self.pl_abstand = paar(self.pl_lx, self.pl_ly)
        self.pl_drehung = QtWidgets.QComboBox()
        for d in (0, 90, 180, 270):
            self.pl_drehung.addItem(f"{d}°", d)
        self.pl_drehung.setToolTip(T("Platine gegen den Uhrzeigersinn drehen"))
        self.pl_dx = self._dspin(0, -1000, 1000, 1, T("Lage der Platinenmitte relativ zur Gehäusemitte (+ = rechts)"))
        self.pl_dy = self._dspin(0, -1000, 1000, 1, T("Lage der Platinenmitte relativ zur Gehäusemitte (+ = oben)"))
        self.pl_lage = paar(self.pl_dx, self.pl_dy)
        self.pl_bolzen = self._dspin(st["bolzen"], 1, 200, 0.5, T("Höhe der Abstandsbolzen über der Rückwand"))
        self.pl_bef = QtWidgets.QComboBox()
        for key, v in skadis.BEFESTIGUNGEN.items():
            self.pl_bef.addItem(T(v[0]), key)
        self.pl_bef.setToolTip(T("Bohrung in den Bolzen: Gewindeeinsatz zum Einschmelzen (mit dem Lötkolben), "
                                 "Kernloch für eine selbstschneidende Schraube oder Durchgangsloch mit "
                                 "Sechskantmutter, die von der Rückseite eingelassen wird (Rückwand wird dafür "
                                 "dicker)"))
        self.pl_bauteile = self._dspin(st["bauteile"], 0, 500, 1, T("Höchstes Bauteil über der Platine – wird gegen "
                                                                     "den Deckel geprüft"))
        frei = QtWidgets.QPushButton(T("Freie Lage suchen"))
        frei.setToolTip(T("Setzt die Platine möglichst mittig ins Gehäuse – so nah an die Mitte, wie sie\n"
                          "neben Wände, Rastzungen und Verbinder passt."))
        frei.clicked.connect(self._platine_frei)
        f.addRow(T("Vorlage:"), self.pl_vorlage)
        f.addRow(T("Platine (B × H):"), self.pl_groesse)
        f.addRow(T("Lochabstand (X × Y):"), self.pl_abstand)
        f.addRow(T("Drehung:"), self.pl_drehung)
        f.addRow(T("Lage X / Y:"), self.pl_lage)
        f.addRow(frei)
        f.addRow(T("Bolzenhöhe:"), self.pl_bolzen)
        f.addRow(T("Befestigung:"), self.pl_bef)
        f.addRow(T("Bauteilhöhe:"), self.pl_bauteile)
        self.pl_vorlage.currentIndexChanged.connect(self._platine_vorlage)
        self._platine_vorlage()
        g.einrichten(self.pl_vorlage, f)
        g.setChecked(False)
        g.toggled.connect(self._geaendert)
        for sig in (self.pl_vorlage.currentIndexChanged, self.pl_drehung.currentIndexChanged,
                    self.pl_bef.currentIndexChanged):
            sig.connect(self._geaendert)
        g.toggled.connect(self._rueckwand_anpassen)
        self.pl_bef.currentIndexChanged.connect(self._rueckwand_anpassen)
        for sp in (self.pl_b, self.pl_h, self.pl_lx, self.pl_ly, self.pl_dx, self.pl_dy, self.pl_bolzen,
                   self.pl_bauteile):
            sp.valueChanged.connect(self._geaendert)
        return g

    def _rueckwand_anpassen(self, *_):
        """Muttern in der Rückseite brauchen eine dickere Rückwand – Feld entsprechend anheben."""
        if self.art.currentData() != "gehaeuse" or not self.pl_gruppe.isChecked():
            return
        m = skadis.rueckwand_min(self._platine_params())
        if self.boden.value() < m - 1e-6:
            self.boden.setValue(m)
            self.statusBar().showMessage(T("Rückwand auf {m} mm angehoben – Platz für die Muttern in der Rückseite.")
                                         .format(m=skadis._z(f"{m:.1f}")), 10000)

    def _platine_vorlage(self, *_):
        key = self.pl_vorlage.currentData()
        if key not in skadis.PLATINEN:              # keine Platine
            return
        eigen = key == "eigen"
        self.pl_form.setRowVisible(self.pl_groesse, eigen)
        self.pl_form.setRowVisible(self.pl_abstand, eigen)
        if not eigen:
            self.pl_bef.setCurrentIndex(max(0, self.pl_bef.findData(skadis.PLATINEN[key][4])))

    def _platine_params(self):
        return dict(vorlage=self.pl_gruppe.vorlage(), b=self.pl_b.value(), h=self.pl_h.value(),
                    lx=self.pl_lx.value(), ly=self.pl_ly.value(), dx=self.pl_dx.value(), dy=self.pl_dy.value(),
                    drehung=self.pl_drehung.currentData(), bolzen=self.pl_bolzen.value(),
                    befestigung=self.pl_bef.currentData(), bauteile=self.pl_bauteile.value())

    def _platine_frei(self):
        p = self.params()
        if not p["platine"]:
            return
        try:
            pts, (B, H) = skadis.verbinder_lagen("gehaeuse", p["spalten"], p["hoehe"], None, p["versatz_x"],
                                                 p["versatz_y"])
            frei = skadis.platine_ausweichen(skadis.platine_normal(p["platine"]), B, H, p["tiefe"], p["boden"],
                                             skadis.klemmdicke(p["platte"]), pts)
        except skadis.ParameterFehler as e:
            QtWidgets.QMessageBox.warning(self, T("Freie Lage suchen"), str(e))
            return
        if frei is None:
            QtWidgets.QMessageBox.information(self, T("Freie Lage suchen"), T(
                "Keine passende Lage gefunden – Gehäuse größer machen, Platine drehen oder Bolzen höher."))
            return
        self.pl_dx.setValue(frei[0])
        self.pl_dy.setValue(frei[1])

    def _links_anpassen(self):
        """Parameterbereich so breit, dass alle Felder ganz zu sehen sind (Inhalt + senkrechte Bildlaufleiste +
        Rahmen). Erst nach dem Anzeigen stehen Schrift und Texte fest -> in showEvent erneut aufrufen."""
        sc = self.links_scroll
        sc.widget().adjustSize()
        inhalt = max(sc.widget().minimumSizeHint().width(), sc.widget().sizeHint().width())
        breite = inhalt + sc.verticalScrollBar().sizeHint().width() + 2 * sc.frameWidth() + 4
        sc.setMinimumWidth(breite)
        groessen = self.split.sizes()
        gesamt = sum(groessen) or self.width()
        if groessen[0] < breite:
            self.split.setSizes([breite, max(400, gesamt - breite)])

    def _verschieben(self, dx, dy, neu=False):
        """Teil um dx/dy Schritte verschieben (neu=True: zurücksetzen)."""
        if neu:
            self.versatz = (0.0, 0.0)
        else:
            s = self.schritt.currentData()
            self.versatz = kanonischer_versatz(self.versatz[0] + dx * s, self.versatz[1] + dy * s)
        self._lage_text()
        self._geaendert()

    def _lage_text(self):
        text = lage_beschreibung(*self.versatz)
        self.lage_info.setText(T("verschoben: ") + text if text else T("Standardlage"))
        self.lage_info.setStyleSheet("color: #e67e22; font-weight: bold;" if text else "color: gray;")

    def _dspin(self, wert, mini, maxi, schritt, tip):
        s = QtWidgets.QDoubleSpinBox()
        s.setRange(mini, maxi)
        s.setSingleStep(schritt)
        s.setDecimals(1)
        s.setSuffix(" mm")
        s.setValue(wert)
        s.setToolTip(tip)
        return s

    def _richtungen_fuellen(self):
        art = self.art.currentData()
        alt = self.richtung.currentData()
        self.richtung.blockSignals(True)
        self.richtung.clear()
        for text, r in RICHTUNG_TEXTE.get(art, []):
            self.richtung.addItem(T(text), r)
        i = self.richtung.findData(alt)
        self.richtung.setCurrentIndex(max(0, i))
        self.richtung.setEnabled(art not in ("gehaeuse", "kreuz"))
        self.richtung.blockSignals(False)
        if hasattr(self, "richtung_label"):
            self.richtung_label.setText(T({"winkel": "Offene Seiten:", "t_stueck": "Abzweig:",
                                           "kreuz": "Abgänge:"}.get(art, "Kabelrichtung:")))

    def mm(self, spin):
        """Wert eines Feldes in mm (im Raster-Modus Zeilen/Spalten × 20)."""
        return spin.value() * skadis.RASTER if self._raster_aktiv and spin in self._raster_felder else spin.value()

    def set_mm(self, spin, wert):
        spin.setValue(wert / skadis.RASTER if self._raster_aktiv and spin in self._raster_felder else wert)

    def _einheit_anwenden(self, *_):
        """Felder zwischen mm und Raster umschalten; die Werte werden umgerechnet (auf ganze Raster gerundet)."""
        raster = self.raster.isChecked()
        alt = {sp: self.mm(sp) for sp in self._raster_felder}
        self._raster_aktiv = raster
        for sp, (einheit, mini, maxi) in self._raster_felder.items():
            sp.blockSignals(True)
            if raster:
                sp.setDecimals(0)
                sp.setRange(mini / skadis.RASTER, maxi / skadis.RASTER)
                sp.setSingleStep(1)
                sp.setSuffix(" " + T(einheit))
                sp.setValue(round(alt[sp] / skadis.RASTER))
            else:
                sp.setDecimals(1)
                sp.setRange(mini, maxi)
                sp.setSingleStep(skadis.RASTER)
                sp.setSuffix(" mm")
                sp.setValue(alt[sp])
            sp.blockSignals(False)
        if hasattr(self, "form"):
            self._geaendert()
            self._waende_aktualisieren()

    def _abzweig_felder(self):
        """Bei Winkel/T-Stück/Kreuzung: Breite und Länge der Abgänge anzeigen."""
        abzweig = self.art.currentData() in skadis.ABZWEIGE
        self.form.setRowVisible(self.abgang_v, abzweig)
        self.form.setRowVisible(self.abgang_h, abzweig)
        self.spalten_label.setText(T("Breite senkr. Abgang (Spalten):" if abzweig else "Spalten (je 20 mm):"))
        self.hoehe_label.setText(T("Breite waagr. Abgang:" if abzweig else "Höhe:"))
        self.hoehe.setToolTip(T("Breite des waagerechten Abgangs (= Höhe des waagerechten Kanals)" if abzweig else
                                "Höhe an der Wand. Vielfache von 20 mm lassen sich lückenlos stapeln."))

    def _waende_aktualisieren(self, *_):
        p = self.params()
        self.kabel.set_waende(skadis.waende_von(p["art"], p["richtung"], p["spalten"], p["hoehe"],
                                                p["abgang_v"], p["abgang_h"]))

    def _standardwerte(self):
        self.platte.setValue(skadis.PLATTE)          # zuerst: legt das Minimum der Rückwand fest
        self.boden.setValue(2)
        self.tiefe.setValue(25)

    def _platte_geaendert(self, *_):
        # Rückwand kann nicht dünner sein als die Klemmdicke des Verbinders
        klemm = round(skadis.klemmdicke(self.platte.value()), 2)
        self.boden.setMinimum(klemm)
        self.boden.setToolTip(T("Stärke der Rückwand (min. {klemm} mm = Klemmdicke des Verbinders). An den "
                                "Verbindern wird sie per runder Mulde auf die Klemmdicke gedünnt.")
                              .format(klemm=i18n.zahl(f"{klemm:.2f}")))

    def _art_geaendert(self, *_):
        kanal = self.art.currentData() != "gehaeuse"
        self.pl_gruppe.setVisible(not kanal)
        self._richtungen_fuellen()
        self._abzweig_felder()
        self._waende_aktualisieren()
        # Standardtiefe beim Umschalten übernehmen, sofern noch die andere Standardtiefe eingestellt ist
        if kanal and self.tiefe.value() == 40:
            self.tiefe.setValue(25)
        elif not kanal and self.tiefe.value() == 25:
            self.tiefe.setValue(40)

    def _ordner_waehlen(self):
        d = QtWidgets.QFileDialog.getExistingDirectory(self, T("Ausgabeordner"), self.ordner.text())
        if d:
            self.ordner.setText(d)

    def params(self):
        return dict(
            art=self.art.currentData(),
            spalten=self.spalten.value(),
            hoehe=self.mm(self.hoehe),
            tiefe=self.tiefe.value(),
            boden=self.boden.value(),
            platte=self.platte.value(),
            richtung=self.richtung.currentData(),
            kabel=tuple(self.kabel.specs()),
            lueftung=self.lueftung.isChecked(),
            abgang_v=self.mm(self.abgang_v),
            abgang_h=self.mm(self.abgang_h),
            versatz_x=self.versatz[0],
            versatz_y=self.versatz[1],
            angeschnitten=self.angeschnitten.isChecked(),
            platine=self._platine_params() if self.art.currentData() == "gehaeuse" and self.pl_gruppe.isChecked()
            else None,
        )

    def auto_name(self, p):
        return skadis.auto_name(p["art"], p["spalten"], p["hoehe"], p["tiefe"], p["richtung"],
                                p["abgang_v"], p["abgang_h"], p["versatz_x"], p["versatz_y"], p["angeschnitten"],
                                p.get("platine"))

    # ---------------- Vorschau ----------------
    def _vorschau_bereich(self):
        w = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        leiste = QtWidgets.QHBoxLayout()
        for text, fn in [("Iso", self.ansicht_iso), ("Vorne (Wandansicht)", self.ansicht_vorne),
                         ("Rückseite", self.ansicht_hinten), ("Seite", self.ansicht_seite),
                         ("Oben", self.ansicht_oben), ("Einpassen", self.einpassen)]:
            b = QtWidgets.QPushButton(T(text))
            b.clicked.connect(fn)
            leiste.addWidget(b)
        leiste.addStretch(1)
        hilfe = QtWidgets.QLabel(T("Links ziehen: drehen · Mausrad: zoomen · Mitte/Shift+Links: verschieben"))
        hilfe.setStyleSheet("color: gray")
        leiste.addWidget(hilfe)
        lay.addLayout(leiste)
        lay.addLayout(anzeige_leiste([self.zeige_deckel, self.zeige_verbinder, self.zeige_abdeckung,
                                      self.zeige_platte, self.zeige_platine]))

        self.vtk = QVTKRenderWindowInteractor(w)
        lay.addWidget(self.vtk, 1)
        self.ren = vtkRenderer()
        self.ren.GradientBackgroundOn()
        self.ren.SetBackground(*farben.f("hintergrund"))
        self.ren.SetBackground2(*farben.f("hintergrund2"))
        self.vtk.GetRenderWindow().AddRenderer(self.ren)
        self.vtk.GetRenderWindow().SetMultiSamples(8)
        iren = self.vtk.GetRenderWindow().GetInteractor()
        iren.SetInteractorStyle(vtkInteractorStyleTrackballCamera())
        vtkMapper.SetResolveCoincidentTopologyToPolygonOffset()

        achsen = vtkAxesActor()
        achsen.SetXAxisLabelText("X")
        achsen.SetYAxisLabelText("Y")
        achsen.SetZAxisLabelText("Z")
        self.achsen_widget = vtkOrientationMarkerWidget()
        self.achsen_widget.SetOrientationMarker(achsen)
        self.achsen_widget.SetInteractor(iren)
        self.achsen_widget.SetViewport(0.0, 0.0, 0.14, 0.2)

        import sanduhr
        self.warte = sanduhr.Sanduhr(self.vtk, T("wird berechnet …"))
        self.warte.move(12, 12)
        self.fehler_hinweis = QtWidgets.QLabel(T("Parameterfehler – Vorschau zeigt den letzten gültigen Stand"), self.vtk)
        self.fehler_hinweis.setStyleSheet("background: rgba(192,57,43,210); color: white; padding: 6px 12px; border-radius: 4px;")
        self.fehler_hinweis.move(12, 48)
        self.fehler_hinweis.setWordWrap(True)
        self.fehler_hinweis.adjustSize()
        self.fehler_hinweis.hide()
        return w

    def showEvent(self, e):
        super().showEvent(e)
        if not getattr(self, "_vtk_init", False):
            self.vtk.Initialize()
            self.achsen_widget.SetEnabled(1)
            self.achsen_widget.InteractiveOff()
            self.vtk.Start()
            self._vtk_init = True
            QtCore.QTimer.singleShot(0, self._links_anpassen)

    def _kamera(self, richtung, oben):
        if not self.ergebnis:
            return
        B, H, Tiefe = self.ergebnis["dims"]
        c = self.ren.GetActiveCamera()
        mitte = np.array([B / 2, H / 2, Tiefe / 2])
        c.SetFocalPoint(*mitte)
        c.SetPosition(*(mitte + np.array(richtung, dtype=float) * 1000))
        c.SetViewUp(*oben)
        self.ren.ResetCamera()
        c.Zoom(1.15)
        self.vtk.GetRenderWindow().Render()

    def ansicht_iso(self):
        self._kamera((0.75, -0.55, 1.0), (0, 1, 0))

    def ansicht_vorne(self):
        self._kamera((0, 0, 1), (0, 1, 0))

    def ansicht_hinten(self):
        self._kamera((0, 0, -1), (0, 1, 0))

    def ansicht_seite(self):
        self._kamera((1, 0, 0), (0, 1, 0))

    def ansicht_oben(self):
        self._kamera((0, 1, 0), (0, 0, -1))

    def einpassen(self):
        self.ren.ResetCamera()
        self.vtk.GetRenderWindow().Render()

    # ---------------- Berechnung ----------------
    def _geaendert(self, *_):
        p = self.params()
        try:
            B, H = skadis.abmessungen(p["art"], p["spalten"], p["hoehe"], p["richtung"], p["abgang_v"], p["abgang_h"])
        except skadis.ParameterFehler:
            B, H = skadis.aussenbreite(p["art"], p["spalten"], p["richtung"])[0], p["hoehe"]
        if p["art"] in skadis.ABZWEIGE:
            bv = skadis.aussenbreite(p["art"], p["spalten"], p["richtung"])[0]
            txt = (T("Senkr. Abgang: {bv} mm breit (wie senkr. Kanal)<br>Gesamt: {B} × {H} mm<br>").format(
                bv=i18n.zahl(f"{bv:.1f}"), B=i18n.zahl(f"{B:.1f}"), H=i18n.zahl(f"{H:.1f}"))
                + ("" if self._raster_aktiv else T("<i>Längen in Vielfachen von 20 mm → Anschluss im Raster</i>")))
        else:
            txt = T("Breite: {B} mm, Höhe: {H} mm").format(B=i18n.zahl(f"{B:.1f}"), H=i18n.zahl(f"{H:.1f}"))
        self.breite_info.setText(txt)
        self.kabel.set_laengen(B, H)
        self.timer.start()

    def berechnen(self):
        if self.rechner is not None and self.rechner.isRunning():
            self.erneut = True
            return
        self.nr += 1
        self.warte.show()
        self.warte.adjustSize()
        self.rechner = Rechner(self.nr, self.params(), self.zeige_platte.isChecked())
        self.rechner.fertig.connect(self._fertig)
        self.rechner.fehler.connect(self._fehler)
        self.rechner.finished.connect(self._thread_ende)
        self.rechner.start()

    def _thread_ende(self):
        if self.erneut:
            self.erneut = False
            self.berechnen()
        else:
            self.warte.hide()

    def _fehler(self, nr, text):
        if nr != self.nr:
            return
        self.export_knopf.setEnabled(False)
        self.fehler_hinweis.setText("⚠ " + text.splitlines()[0])
        self.fehler_hinweis.setMaximumWidth(max(300, self.vtk.width() - 40))
        self.fehler_hinweis.adjustSize()
        self.fehler_hinweis.show()
        self.info.setText(f"<span style='color:#c0392b'><b>{T('Fehler')}:</b> {text}</span>")
        self.statusBar().showMessage(T("Fehler in den Parametern"))

    def _farben_neu(self):
        """Farbprofil gewechselt: Hintergrund und vorhandene Teile neu einfärben (erstes Element = Fläche)."""
        if getattr(self, "ren", None) is None:
            return
        self.ren.SetBackground(*farben.f("hintergrund"))
        self.ren.SetBackground2(*farben.f("hintergrund2"))
        if getattr(self, "ergebnis", None):
            schluessel = {"u": farben.unterteil_key(self.ergebnis["params"]["art"]),
                          "d": farben.deckel_key(self.ergebnis["params"]["art"]), "p": "platte",
                          "v": "verbinder", "a": "abdeckung", "pl": "platine"}
            for k, key in schluessel.items():
                if self.actors.get(k):
                    self.actors[k][0].GetProperty().SetColor(*farben.f(key))
        if getattr(self, "_vtk_init", False):
            self.vtk.GetRenderWindow().Render()

    def _fertig(self, nr, erg):
        if nr != self.nr:
            return
        alte_dims = self.ergebnis["dims"] if self.ergebnis else None
        self.ergebnis = erg
        self.export_knopf.setEnabled(True)
        self.fehler_hinweis.hide()
        for liste in self.actors.values():
            for a in liste:
                self.ren.RemoveActor(a)
        self.actors["u"] = actors(*erg["netz_u"], farben.f(farben.unterteil_key(erg["params"]["art"])))
        self.actors["d"] = actors(*erg["netz_d"], farben.f(farben.deckel_key(erg["params"]["art"])))
        self.actors["p"] = actors(*erg["netz_p"], farben.f("platte"), opacity=0.55, kanten=False) if erg["netz_p"] \
            else []
        self.actors["v"] = []
        self.verbinder_lagen = []        # (Actor, x, y) je Verbinder – jeder dreht um seine eigene Achse
        if erg["netz_v"]:
            vorlage = actors(*erg["netz_v"], farben.f("verbinder"))
            for x, y in erg["pts"]:
                for v in vorlage:
                    a = vtkActor()
                    a.SetMapper(v.GetMapper())
                    a.SetProperty(v.GetProperty())
                    self.actors["v"].append(a)
                    self.verbinder_lagen.append((a, x, y))
        self.actors["a"] = actors(*erg["netz_a"], farben.f("abdeckung")) if erg["netz_a"] else []
        self.actors["pl"] = actors(*erg["netz_pl"], farben.f("platine")) if erg.get("netz_pl") else []
        self.actors["raum"] = actors(*erg["netz_raum"], FARBE_BAURAUM, opacity=0.18, kanten=False) \
            if erg.get("netz_raum") else []
        for liste in self.actors.values():
            for a in liste:
                self.ren.AddActor(a)
        B, H, Tiefe = erg["dims"]
        p = erg["params"]
        z = i18n.zahl
        self.info.setText(
            f"<b>{T(ART_NAME.get(p['art'], p['art']))}</b><br>"
            + T("Außenmaß: {B} × {H} × {T} mm (+ {D} mm Deckel)").format(
                B=z(f"{B:.1f}"), H=z(f"{H:.1f}"), T=z(f"{Tiefe:.1f}"), D=z(f"{skadis.DECKEL:g}")) + "<br>"
            + T("Langlöcher / Verbinder: {n}").format(n=len(erg["pts"])) + "<br>"
            + T("Klemmdicke an Verbindern: {k} mm").format(k=z(f"{skadis.klemmdicke(p['platte']):.2f}")) + "<br>"
            + T("Innenraum frei bis Rastzunge: {f} mm").format(f=z(f"{Tiefe - p['boden'] - skadis.D_ZUNGE:.1f}"))
            + (("<br>" + T("Platine: {n} Abstandsbolzen, {w} Verbinder entfallen").format(
                n=len(skadis.platine_geometrie(skadis.platine_normal(p["platine"]))[2]), w=erg["entfallen"]))
               if erg.get("netz_pl") else ""))
        self.statusBar().showMessage(T("Vorschau aktualisiert"))
        self._sichtbarkeit()
        if not self.kamera_gesetzt:
            self.ansicht_iso()
            self.kamera_gesetzt = True
        elif alte_dims != erg["dims"]:
            self.einpassen()
        else:
            self.ren.ResetCameraClippingRange()
            self.vtk.GetRenderWindow().Render()

    def _sichtbarkeit(self, *_):
        z = self.explosion.value()
        for a in self.actors["d"]:
            a.SetVisibility(self.zeige_deckel.isChecked())
            a.SetPosition(0, 0, z)
        for a in self.actors["p"]:
            a.SetVisibility(self.zeige_platte.isChecked())
        for a in self.actors["pl"] + self.actors["raum"]:
            a.SetVisibility(self.zeige_platine.isChecked())
        # Verbinder: erstes Viertel des Reglers 0..90° drehen, danach bis 80 mm nach vorn ziehen
        t = self.hub_verbinder.value() / self.hub_verbinder.maximum()
        winkel = 90.0 * min(t / 0.25, 1.0)
        hub = 80.0 * max(0.0, (t - 0.25) / 0.75)
        for a, x, y in getattr(self, "verbinder_lagen", []):
            a.SetVisibility(self.zeige_verbinder.isChecked())
            a.SetOrientation(0, 0, winkel)
            a.SetPosition(x, y, hub)
        for a in self.actors["a"]:
            a.SetVisibility(self.zeige_abdeckung.isChecked())
            a.SetPosition(0, 0, self.hub_abdeckung.value())
        self.ren.ResetCameraClippingRange()
        self.vtk.GetRenderWindow().Render()

    # ---------------- Export ----------------
    def exportieren(self):
        p = self.params()
        if self.rechner is not None and self.rechner.isRunning():
            # CadQuery (Selektor-Parser) ist nicht threadsicher -> laufende Vorschau abwarten
            QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
            self.rechner.wait()
            QtWidgets.QApplication.restoreOverrideCursor()
        if not self.ergebnis or self.ergebnis["params"] != p:
            QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
            try:
                with skadis.CAD_LOCK:
                    u, d, pts, dims = skadis.bauteil(**p)
            except skadis.ParameterFehler as e:
                QtWidgets.QApplication.restoreOverrideCursor()
                QtWidgets.QMessageBox.warning(self, T("Fehler"), str(e))
                return
            QtWidgets.QApplication.restoreOverrideCursor()
        else:
            u, d, pts, dims = (self.ergebnis[k] for k in ("unterteil", "deckel", "pts", "dims"))
        name = self.name.text().strip() or self.auto_name(p)
        ordner = self.ordner.text().strip() or os.path.join(HIER, "ausgabe")
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            with skadis.CAD_LOCK:
                dateien = list(skadis.export(u, d, name, ordner, dims))
                if self.baugruppe.isChecked():
                    dateien.append(skadis.export_baugruppe(u, d, pts, name, ordner, p["platte"], farben={
                        "unterteil": farben.f(farben.unterteil_key(p["art"])), "deckel": farben.f(farben.deckel_key(p["art"])),
                        "verbinder": farben.f("verbinder"), "abdeckung": farben.f("abdeckung")}))
                if self.mit_verbinder.isChecked():
                    dateien.extend(skadis.export_verbinder(ordner))
        except Exception as e:  # noqa: BLE001
            QtWidgets.QApplication.restoreOverrideCursor()
            QtWidgets.QMessageBox.critical(self, T("Export fehlgeschlagen"), str(e))
            return
        QtWidgets.QApplication.restoreOverrideCursor()
        self.statusBar().showMessage(T("Exportiert: ") + ", ".join(os.path.basename(x) for x in dateien), 15000)
        box = QtWidgets.QMessageBox(self)
        box.setWindowTitle(T("Export fertig"))
        box.setText(T("Gespeichert:\n") + "\n".join(dateien))
        oeffnen = box.addButton(T("Ordner öffnen"), QtWidgets.QMessageBox.ActionRole)
        box.addButton(QtWidgets.QMessageBox.Ok)
        box.exec()
        if box.clickedButton() == oeffnen:
            os.startfile(os.path.abspath(ordner))

    # ---------------- Einstellungen merken ----------------
    def _laden(self):
        s = self.settings
        if s.value("art") is None:
            return
        self.art.setCurrentIndex(max(0, self.art.findData(s.value("art"))))
        self.richtung.setCurrentIndex(max(0, self.richtung.findData(s.value("richtung"))))
        self.spalten.setValue(int(s.value("spalten", 2)))
        self.raster.setChecked(s.value("raster", "true") == "true")
        self.set_mm(self.hoehe, float(s.value("hoehe", 100)))
        self.tiefe.setValue(float(s.value("tiefe", 25)))
        self.boden.setValue(float(s.value("boden", 3)))
        self.platte.setValue(float(s.value("platte", skadis.PLATTE)))
        self.set_mm(self.abgang_v, float(s.value("abgang_v", 20)))
        self.set_mm(self.abgang_h, float(s.value("abgang_h", 20)))
        self.baugruppe.setChecked(s.value("baugruppe", "false") == "true")
        self.mit_verbinder.setChecked(s.value("mit_verbinder", "false") == "true")
        self.lueftung.setChecked(s.value("lueftung", "false") == "true")
        try:
            pl = json.loads(s.value("platine", "") or "{}")
        except ValueError:
            pl = {}
        if pl:
            self.pl_vorlage.setCurrentIndex(max(0, self.pl_vorlage.findData(pl.get("vorlage"))))
            self.pl_gruppe.setChecked(bool(pl.get("an")))
            for k, sp in (("b", self.pl_b), ("h", self.pl_h), ("lx", self.pl_lx), ("ly", self.pl_ly),
                          ("dx", self.pl_dx), ("dy", self.pl_dy), ("bolzen", self.pl_bolzen),
                          ("bauteile", self.pl_bauteile)):
                if k in pl:
                    sp.setValue(float(pl[k]))
            self.pl_drehung.setCurrentIndex(max(0, self.pl_drehung.findData(int(pl.get("drehung", 0)))))
            self.pl_bef.setCurrentIndex(max(0, self.pl_bef.findData(pl.get("befestigung"))))
        self.angeschnitten.setChecked(s.value("angeschnitten", "false") == "true")
        self.versatz = kanonischer_versatz(float(s.value("versatz_x", 0)), float(s.value("versatz_y", 0)))
        self.schritt.setCurrentIndex(max(0, self.schritt.findData(float(s.value("schritt", 10)))))
        self._lage_text()
        self.ordner.setText(s.value("ordner", self.ordner.text()))
        for spec in s.value("kabel", []) or []:
            try:
                wand, b, h, pos = skadis.parse_kabel(spec)
                self.kabel.neu(wand, b, h, pos or 0.0)
            except Exception:  # noqa: BLE001
                pass
        self.timer.stop()

    # ---------------- VR-Ansicht ----------------
    def vr_umschalten(self):
        if self.vr is not None and self.vr.state() != QtCore.QProcess.NotRunning:
            self._vr_beenden()
            return
        if not self.ergebnis:
            QtWidgets.QMessageBox.information(self, T("VR-Ansicht"), T("Noch keine Vorschau berechnet."))
            return
        erg, p = self.ergebnis, self.ergebnis["params"]
        daten = {}
        for teil, key in (("unterteil", "netz_u"), ("deckel", "netz_d"), ("verbinder", "netz_v"),
                          ("abdeckung", "netz_a"), ("platte", "netz_p")):
            if erg.get(key) is not None:
                daten[teil + "_v"] = erg[key][0].astype(np.float32)
                daten[teil + "_t"] = erg[key][1].astype(np.int32)
        daten["pts"] = np.array(erg["pts"], dtype=np.float64).reshape(-1, 2)
        B, H, Tiefe = erg["dims"]
        titel = T(ART_NAME.get(p["art"], p["art"]))
        r = next((t for t, rr in RICHTUNG_TEXTE.get(p["art"], []) if rr == p["richtung"] and rr), "")
        if r:
            titel += " – " + T(r).split("  ", 1)[-1]     # ohne Rahmensymbol (┬ ┤ …), Schrift in der Brille
        meta = dict(name=self.name.text().strip() or self.auto_name(p), titel=titel,
                    platte_deckend=QtCore.QSettings("SkadisGenerator", "Anordnung").value("vr_platte_deckend", "false") == "true",
                    info=T("{B} × {H} × {T} mm  ·  {n} Verbinder").format(
                        B=i18n.zahl(f"{B:.1f}"), H=i18n.zahl(f"{H:.1f}"), T=i18n.zahl(f"{Tiefe:.1f}"), n=len(erg["pts"])),
                    deckel_z=float(self.explosion.value()),
                    ausbau=self.hub_verbinder.value() / self.hub_verbinder.maximum(),
                    platte=self.zeige_platte.isChecked(),
                    sichtbar=dict(deckel=self.zeige_deckel.isChecked(), verbinder=self.zeige_verbinder.isChecked(),
                                  abdeckung=self.zeige_abdeckung.isChecked()),
                    farben={**farben.fuer_vr(), "unterteil": list(farben.rgb(farben.unterteil_key(p["art"]))),
                            "deckel": list(farben.rgb(farben.deckel_key(p["art"])))})
        pfad = os.path.join(tempfile.gettempdir(), "skadis_vr_szene.npz")
        np.savez_compressed(pfad, meta=np.array(json.dumps(meta)), **daten)
        self.vr = QtCore.QProcess(self)
        self.vr.setProcessChannelMode(QtCore.QProcess.MergedChannels)
        self.vr.readyReadStandardOutput.connect(self._vr_ausgabe)
        self.vr.finished.connect(self._vr_ende)
        self.vr_meldung = ""
        self.vr.start(sys.executable, ["-u", os.path.join(HIER, "vr_ansicht.py"), pfad, "--lang", i18n.LANG])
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
            self.statusBar().showMessage(T("VR-Ansicht: ") + self.vr_meldung, 15000)
            QtWidgets.QMessageBox.warning(self, T("VR-Ansicht"), self.vr_meldung)
        else:
            self.statusBar().showMessage(T("VR-Ansicht beendet"), 5000)

    def _vr_beenden(self):
        """VR-Prozess samt Unterprozess (je Laufzeit einer) beenden."""
        if self.vr is None or self.vr.state() == QtCore.QProcess.NotRunning:
            return
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(self.vr.processId())], capture_output=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.vr.waitForFinished(3000)

    def zur_anordnung(self):
        if self.anordnung is not None:
            self.anordnung.hinzufuegen(self.params())
            self.statusBar().showMessage(T("Zur Anordnung hinzugefügt"), 5000)

    def closeEvent(self, e):
        if self.anordnung is not None and self.anordnung.editor is self:
            self.anordnung.editor = None
        self._vr_beenden()
        try:            # das Fenster wird erst später gelöscht – bis dahin keine Farbwechsel mehr annehmen
            farben.melder.geaendert.disconnect(self._farben_neu)
        except (RuntimeError, TypeError):
            pass
        self.einstellungen_speichern()
        if self.rechner is not None:
            self.rechner.wait(5000)
        self.vtk.Finalize()
        super().closeEvent(e)

    def einstellungen_speichern(self):
        """Aktuelle Eingaben in die Einstellungen schreiben (beim Schließen und für „Projekt speichern“)."""
        p = self.params()
        s = self.settings
        s.setValue("baugruppe", "true" if self.baugruppe.isChecked() else "false")
        s.setValue("mit_verbinder", "true" if self.mit_verbinder.isChecked() else "false")
        for k in ("art", "richtung", "spalten", "hoehe", "tiefe", "boden", "platte", "abgang_v", "abgang_h"):
            s.setValue(k, p[k])
        s.setValue("lueftung", "true" if p["lueftung"] else "false")
        s.setValue("angeschnitten", "true" if p["angeschnitten"] else "false")
        s.setValue("platine", json.dumps({**self._platine_params(), "an": self.pl_gruppe.isChecked()}))
        s.setValue("versatz_x", self.versatz[0])
        s.setValue("versatz_y", self.versatz[1])
        s.setValue("schritt", self.schritt.currentData())
        s.setValue("raster", "true" if self.raster.isChecked() else "false")
        s.setValue("kabel", list(p["kabel"]))
        s.setValue("ordner", self.ordner.text())


def zahlenformat():
    """Zahlen in den Eingabefeldern passend zur Sprache (Dezimalpunkt bzw. -komma)."""
    if i18n.LANG == "en":
        QtCore.QLocale.setDefault(QtCore.QLocale(QtCore.QLocale.English, QtCore.QLocale.UnitedStates))
    else:
        QtCore.QLocale.setDefault(QtCore.QLocale(QtCore.QLocale.German, QtCore.QLocale.Germany))


def main():
    QtWidgets.QApplication.setAttribute(QtCore.Qt.AA_ShareOpenGLContexts)
    app = QtWidgets.QApplication(sys.argv)
    app.setStyle("Fusion")
    i18n.set_language(QtCore.QSettings("SkadisGenerator", "GUI").value("sprache", "auto"))
    zahlenformat()
    radsperre = RadSperre(app)
    app.installEventFilter(radsperre)
    import symbole
    symbole.einrichten(app)           # farbige Symbole auf allen Knöpfen und Menüeinträgen
    import anordnung       # erst hier: das Modul importiert seinerseits skadis_gui
    f = anordnung.AnordnungsFenster()
    f.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
