"""
Farbprofile: eine Farbe je Bauteil (Lochplatte, Kanal, Winkel, T-Stück, Kreuzung, Gehäuse, Deckel, Gehäusedeckel, Verbinder …).

„Standard“ sind die bisherigen Farben und lässt sich nicht ändern. Eigene Profile liegen in den
Einstellungen (QSettings „SkadisGenerator/Farben“) und lassen sich als .json-Datei weitergeben.
Benutzt von Teil-Editor, Anordnung, VR-Ansicht (Farben werden mitgeschickt) und STEP-Baugruppen.
"""
import json

from PySide6 import QtCore, QtGui, QtWidgets

from i18n import T

STANDARD_NAME = "Standard"

# (Schlüssel, Bezeichnung, Standardfarbe 0–255) – Reihenfolge = Reihenfolge im Dialog
KATEGORIEN = [
    ("platte", "Skådis-Lochplatte", (237, 232, 219)),
    ("kanal", "Kanal", (77, 140, 217)),
    ("winkel", "Winkel", (77, 140, 217)),
    ("t_stueck", "T-Stück", (77, 140, 217)),
    ("kreuz", "Kreuzung", (77, 140, 217)),
    ("gehaeuse", "Gehäuse", (77, 140, 217)),
    ("deckel", "Deckel", (235, 158, 64)),
    ("gehaeuse_deckel", "Gehäusedeckel", (235, 158, 64)),
    ("verbinder", "Verbinder", (51, 51, 56)),
    ("abdeckung", "Verriegelung", (204, 209, 214)),
    ("platine", "Platine (Vorschau)", (33, 128, 71)),
    ("hintergrund", "Hintergrund unten", (41, 46, 56)),
    ("hintergrund2", "Hintergrund oben", (92, 99, 115)),
]
STANDARD = {k: f for k, _, f in KATEGORIEN}
# Die drei Farben, in denen IKEA die Skådis-Lochplatte verkauft (Schnellwahl im Dialog)
PLATTEN_FARBEN = [("Weiß", (240, 240, 236)), ("Schwarz", (38, 38, 40)), ("Holz", (196, 158, 112))]
UNTERTEILE = ("kanal", "winkel", "t_stueck", "kreuz", "gehaeuse")
DATEI_KENNUNG = "skadis_farbprofil"

_vorschau = None          # Farben, die der Dialog gerade ausprobiert (noch nicht übernommen)
_cache = None


class _Melder(QtCore.QObject):
    geaendert = QtCore.Signal()


melder = _Melder()


def _settings():
    return QtCore.QSettings("SkadisGenerator", "Farben")


def _vollstaendig(farben):
    """Fehlende Einträge mit Standard auffüllen, Werte auf (r, g, b) 0–255 bringen."""
    erg = dict(STANDARD)
    for k, f in (farben or {}).items():
        if k in STANDARD:
            try:
                erg[k] = tuple(max(0, min(255, int(c))) for c in f)[:3]
            except (TypeError, ValueError):
                pass
    if farben and "gehaeuse_deckel" not in farben:      # ältere Profile: Gehäusedeckel wie die übrigen Deckel
        erg["gehaeuse_deckel"] = erg["deckel"]
    return erg


def eigene_profile():
    """{Name: Farben} der gespeicherten Profile (ohne Standard)."""
    try:
        d = json.loads(_settings().value("profile", "{}") or "{}")
    except (TypeError, ValueError):
        d = {}
    return {n: _vollstaendig(f) for n, f in d.items() if n != STANDARD_NAME}


def namen():
    return [STANDARD_NAME] + sorted(eigene_profile(), key=str.lower)


def profil(name):
    return dict(STANDARD) if name == STANDARD_NAME else eigene_profile().get(name, dict(STANDARD))


def aktiv_name():
    n = _settings().value("aktiv", STANDARD_NAME) or STANDARD_NAME
    return n if n == STANDARD_NAME or n in eigene_profile() else STANDARD_NAME


def _melden():
    global _cache
    _cache = None
    melder.geaendert.emit()


def setze_aktiv(name):
    _settings().setValue("aktiv", name)
    _melden()


def speichern(name, farben):
    if name == STANDARD_NAME:
        raise ValueError(T("„Standard“ kann nicht überschrieben werden."))
    d = {n: {k: list(v) for k, v in f.items()} for n, f in eigene_profile().items()}
    d[name] = {k: list(v) for k, v in _vollstaendig(farben).items()}
    _settings().setValue("profile", json.dumps(d))
    _melden()


def loeschen(name):
    d = {n: {k: list(v) for k, v in f.items()} for n, f in eigene_profile().items() if n != name}
    s = _settings()
    s.setValue("profile", json.dumps(d))
    if s.value("aktiv") == name:
        s.setValue("aktiv", STANDARD_NAME)
    _melden()


def vorschau(farben):
    """Farben vorübergehend anzeigen (None = wieder das aktive Profil)."""
    global _vorschau
    _vorschau = None if farben is None else _vollstaendig(farben)
    _melden()


def aktiv():
    """Die gerade gültigen Farben {Schlüssel: (r, g, b) 0–255}."""
    global _cache
    if _vorschau is not None:
        return dict(_vorschau)
    if _cache is None:
        _cache = profil(aktiv_name())
    return dict(_cache)


def rgb(key):
    return aktiv().get(key, (128, 128, 128))


def f(key):
    """Farbe als (r, g, b) 0–1 für VTK / CadQuery."""
    return tuple(c / 255.0 for c in rgb(key))


def unterteil_key(art):
    return art if art in UNTERTEILE else "kanal"


def deckel_key(art):
    return "gehaeuse_deckel" if art == "gehaeuse" else "deckel"


def fuer_vr():
    """Farben für die VR-Ansicht (JSON-tauglich)."""
    return {k: list(v) for k, v in aktiv().items()}


# ------------------------------------------------------------------ Dateien
def datei_schreiben(pfad, name, farben):
    with open(pfad, "w", encoding="utf-8") as fh:
        json.dump({DATEI_KENNUNG: 1, "name": name, "farben": {k: list(v) for k, v in _vollstaendig(farben).items()}},
                  fh, ensure_ascii=False, indent=2)


def datei_lesen(pfad):
    with open(pfad, encoding="utf-8") as fh:
        d = json.load(fh)
    if not isinstance(d, dict) or DATEI_KENNUNG not in d or not isinstance(d.get("farben"), dict):
        raise ValueError(T("Die Datei ist kein Farbprofil des Skadis-Generators."))
    return str(d.get("name") or "").strip(), _vollstaendig(d["farben"])


# ------------------------------------------------------------------ Dialog
def _knopf_stil(c):
    hell = 0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2] > 140
    return (f"background: rgb({c[0]},{c[1]},{c[2]}); color: {'black' if hell else 'white'};"
            "border: 1px solid #555; padding: 4px 10px; min-width: 90px;")


class FarbDialog(QtWidgets.QDialog):
    """Profile wählen, Farben ändern (mit Live-Vorschau), speichern / löschen / importieren / exportieren."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(T("Farbprofile"))
        self.name = aktiv_name()
        self.farben = profil(self.name)
        self.geaendert = False

        lay = QtWidgets.QVBoxLayout(self)
        oben = QtWidgets.QHBoxLayout()
        oben.addWidget(QtWidgets.QLabel(T("Profil:")))
        self.auswahl = QtWidgets.QComboBox()
        self.auswahl.setMinimumWidth(180)
        oben.addWidget(self.auswahl, 1)
        lay.addLayout(oben)

        knoepfe = QtWidgets.QHBoxLayout()
        self.k_speichern = QtWidgets.QPushButton(T("Speichern"))
        self.k_unter = QtWidgets.QPushButton(T("Speichern unter …"))
        self.k_loeschen = QtWidgets.QPushButton(T("Löschen"))
        for k in (self.k_speichern, self.k_unter, self.k_loeschen):
            knoepfe.addWidget(k)
        lay.addLayout(knoepfe)
        knoepfe2 = QtWidgets.QHBoxLayout()
        self.k_import = QtWidgets.QPushButton(T("Importieren …"))
        self.k_export = QtWidgets.QPushButton(T("Exportieren …"))
        self.k_standard = QtWidgets.QPushButton(T("Standardfarben einsetzen"))
        for k in (self.k_import, self.k_export, self.k_standard):
            knoepfe2.addWidget(k)
        lay.addLayout(knoepfe2)

        gruppe = QtWidgets.QGroupBox(T("Farben"))
        raster = QtWidgets.QGridLayout(gruppe)
        self.farb_knoepfe = {}
        for i, (k, text, _) in enumerate(KATEGORIEN):
            raster.addWidget(QtWidgets.QLabel(T(text)), i, 0)
            b = QtWidgets.QPushButton()
            b.clicked.connect(lambda _=False, key=k: self._farbe_waehlen(key))
            raster.addWidget(b, i, 1)
            self.farb_knoepfe[k] = b
            if k == "platte":                        # Skådis-Farben von IKEA zur Schnellwahl
                zeile = QtWidgets.QHBoxLayout()
                for name, c in PLATTEN_FARBEN:
                    v = QtWidgets.QPushButton(T(name))
                    v.setStyleSheet(_knopf_stil(c).replace("min-width: 90px;", "min-width: 50px;"))
                    v.setToolTip(T("Farbe der IKEA-Platte „{n}“ einsetzen").format(n=T(name)))
                    v.clicked.connect(lambda _=False, key=k, farbe=c: self._farbe_setzen(key, farbe))
                    zeile.addWidget(v)
                raster.addLayout(zeile, i, 2)
        lay.addWidget(gruppe)
        self.hinweis = QtWidgets.QLabel()
        self.hinweis.setStyleSheet("color: gray")
        self.hinweis.setWordWrap(True)
        lay.addWidget(self.hinweis)

        box = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        box.button(QtWidgets.QDialogButtonBox.Ok).setText(T("Übernehmen"))
        box.button(QtWidgets.QDialogButtonBox.Cancel).setText(T("Abbrechen"))
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        lay.addWidget(box)

        self.k_speichern.clicked.connect(self._speichern)
        self.k_unter.clicked.connect(self._speichern_unter)
        self.k_loeschen.clicked.connect(self._loeschen)
        self.k_import.clicked.connect(self._importieren)
        self.k_export.clicked.connect(self._exportieren)
        self.k_standard.clicked.connect(self._standard_einsetzen)
        self.auswahl.currentIndexChanged.connect(self._profil_gewaehlt)
        self._liste_neu()
        self._anzeigen()

    # ---------------- Anzeige
    def _liste_neu(self):
        self.auswahl.blockSignals(True)
        self.auswahl.clear()
        for n in namen():
            self.auswahl.addItem(T(n) if n == STANDARD_NAME else n, n)
        self.auswahl.setCurrentIndex(max(0, self.auswahl.findData(self.name)))
        self.auswahl.blockSignals(False)

    def _anzeigen(self):
        for k, b in self.farb_knoepfe.items():
            c = self.farben[k]
            b.setText(f"#{c[0]:02X}{c[1]:02X}{c[2]:02X}")
            b.setStyleSheet(_knopf_stil(c))
        standard = self.name == STANDARD_NAME
        self.k_speichern.setEnabled(not standard and self.geaendert)
        self.k_loeschen.setEnabled(not standard)
        if standard:
            text = T("„Standard“ lässt sich nicht ändern – geänderte Farben mit „Speichern unter …“ "
                     "als eigenes Profil sichern.")
        else:
            text = T("Änderungen noch nicht gespeichert.") if self.geaendert else ""
        self.hinweis.setText(text)
        vorschau(self.farben)

    def _verwerfen_ok(self):
        if not self.geaendert:
            return True
        return QtWidgets.QMessageBox.question(
            self, T("Farbprofile"), T("Geänderte Farben verwerfen?")) == QtWidgets.QMessageBox.Yes

    # ---------------- Aktionen
    def _profil_gewaehlt(self, *_):
        neu = self.auswahl.currentData()
        if neu == self.name:
            return
        if not self._verwerfen_ok():
            self._liste_neu()
            return
        self.name, self.farben, self.geaendert = neu, profil(neu), False
        self._anzeigen()

    def _farbe_waehlen(self, key):
        c = self.farben[key]
        neu = QtWidgets.QColorDialog.getColor(QtGui.QColor(*c), self, T(dict((k, t) for k, t, _ in KATEGORIEN)[key]))
        if neu.isValid() and (neu.red(), neu.green(), neu.blue()) != tuple(c):
            self.farben[key] = (neu.red(), neu.green(), neu.blue())
            self.geaendert = True
            self._anzeigen()

    def _farbe_setzen(self, key, c):
        if tuple(self.farben[key]) != tuple(c):
            self.farben[key] = tuple(c)
            self.geaendert = True
            self._anzeigen()

    def _standard_einsetzen(self):
        if self.farben != STANDARD:
            self.farben = dict(STANDARD)
            self.geaendert = True
            self._anzeigen()

    def _speichern(self):
        if self.name == STANDARD_NAME:
            return self._speichern_unter()
        speichern(self.name, self.farben)
        self.geaendert = False
        self._anzeigen()
        return True

    def _name_fragen(self, vorschlag=""):
        while True:
            name, ok = QtWidgets.QInputDialog.getText(self, T("Speichern unter"), T("Name des Profils:"),
                                                      text=vorschlag)
            name = name.strip()
            if not ok or not name:
                return None
            if name == STANDARD_NAME or name == T(STANDARD_NAME):
                QtWidgets.QMessageBox.warning(self, T("Farbprofile"), T("„Standard“ kann nicht überschrieben werden."))
                continue
            if name in eigene_profile() and QtWidgets.QMessageBox.question(
                    self, T("Farbprofile"), T("Profil „{n}“ überschreiben?").format(n=name)) != QtWidgets.QMessageBox.Yes:
                continue
            return name

    def _speichern_unter(self):
        name = self._name_fragen("" if self.name == STANDARD_NAME else self.name)
        if name is None:
            return False
        speichern(name, self.farben)
        self.name, self.geaendert = name, False
        self._liste_neu()
        self._anzeigen()
        return True

    def _loeschen(self):
        if self.name == STANDARD_NAME:
            return
        if QtWidgets.QMessageBox.question(self, T("Farbprofile"), T("Profil „{n}“ löschen?").format(
                n=self.name)) != QtWidgets.QMessageBox.Yes:
            return
        loeschen(self.name)
        self.name, self.farben, self.geaendert = STANDARD_NAME, dict(STANDARD), False
        self._liste_neu()
        self._anzeigen()

    def _importieren(self):
        pfad, _ = QtWidgets.QFileDialog.getOpenFileName(self, T("Farbprofil importieren"), "",
                                                        T("Farbprofil (*.json)"))
        if not pfad:
            return
        try:
            name, farben = datei_lesen(pfad)
        except (OSError, ValueError) as e:
            QtWidgets.QMessageBox.critical(self, T("Farbprofile"), str(e))
            return
        if not self._verwerfen_ok():
            return
        name = self._name_fragen(name)
        if name is None:
            return
        speichern(name, farben)
        self.name, self.farben, self.geaendert = name, farben, False
        self._liste_neu()
        self._anzeigen()

    def _exportieren(self):
        name = self.name if self.name != STANDARD_NAME else T(STANDARD_NAME)
        pfad, _ = QtWidgets.QFileDialog.getSaveFileName(self, T("Farbprofil exportieren"), f"{name}.json",
                                                        T("Farbprofil (*.json)"))
        if not pfad:
            return
        try:
            datei_schreiben(pfad, name, self.farben)
        except OSError as e:
            QtWidgets.QMessageBox.critical(self, T("Farbprofile"), str(e))

    # ---------------- Schließen
    def accept(self):
        if self.geaendert:
            if not self._speichern():           # bei Standard: „Speichern unter …“, abgebrochen -> offen bleiben
                return
        vorschau(None)
        setze_aktiv(self.name)
        super().accept()

    def reject(self):
        vorschau(None)
        super().reject()


def menue_einrichten(fenster):
    """Menü „Farben“ im Hauptfenster: Profil schnell wechseln + Dialog öffnen."""
    menue = fenster.menuBar().addMenu(T("Farben"))

    def fuellen():
        menue.clear()
        gruppe = QtGui.QActionGroup(menue)
        aktuell = aktiv_name()
        for n in namen():
            a = menue.addAction(T(n) if n == STANDARD_NAME else n)
            a.setCheckable(True)
            a.setChecked(n == aktuell)
            a.triggered.connect(lambda _=False, name=n: setze_aktiv(name))
            gruppe.addAction(a)
        menue.addSeparator()
        menue.addAction(T("Farbprofile bearbeiten …")).triggered.connect(lambda: FarbDialog(fenster).exec())

    menue.aboutToShow.connect(fuellen)
    fuellen()
    return menue
