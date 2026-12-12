"""
Symbole (farbige Emoji) für Knöpfe und Menüeinträge aller Fenster.

Die Zuordnung geht über die deutsche Beschriftung (vor der Übersetzung). Ein Ereignisfilter der Anwendung
setzt das Symbol, sobald ein Knopf gezeichnet bzw. ein Menü geöffnet wird – auch wenn sich die Beschriftung
später ändert (z. B. „In VR-Brille ansehen“ ↔ „VR-Ansicht beenden“). Neue Knöpfe: Eintrag in SYMBOLE.
"""
from PySide6 import QtCore, QtGui, QtWidgets

from i18n import T

SCHRIFT = "Segoe UI Emoji"

# deutsche Beschriftung -> Emoji
SYMBOLE = {
    # Anordnung – Datei
    "Projekt speichern …": "💾",
    "Projekt laden …": "📂",
    "Nur Anordnung speichern …": "📝",
    "Nur Anordnung laden …": "📄",
    "Stückliste …": "📋",
    "Alle Teile als STEP …": "📦",
    "Anordnung als STEP …": "🧱",
    "Gewähltes Teil als STEP …": "🧩",
    "Als CSV speichern …": "📊",
    "Schließen": "✖️",
    # Anordnung – Teile
    "Teil einstellen …": "🔧",
    "Kanal zeichnen …": "✏️",
    "Verlauf planen …": "📐",
    "Duplizieren": "📑",
    "Entfernen": "🗑️",
    "Alle entfernen": "🧹",
    # VR
    "In VR-Brille ansehen": "🥽",
    "VR-Ansicht beenden": "⏹️",
    # Ansichten
    "Vorne (Wandansicht)": "🖼️",
    "Iso": "🧊",
    "Rückseite": "🔁",
    "Seite": "↔️",
    "Oben": "⬇️",
    "Einpassen": "🔍",
    # Ein-/Ausblenden
    "Deckel": "🟧",
    "Verbinder": "🔩",
    "Verriegelung": "🔒",
    "Lochplatte": "🔳",
    "Platine + Bauraum": "🟩",
    # Teil-Editor
    "Zur Anordnung hinzufügen": "➕",
    "STEP-Dateien exportieren": "📦",
    "Standardwerte": "♻️",
    "Freie Lage suchen": "🎯",
    "– entfernen": "🗑️",
    # Zeichnen / Planen
    "Auf die Lochplatte übernehmen": "✅",
    "Rückgängig": "↩️",
    "Leeren": "🧹",
    # Farben
    "Speichern": "💾",
    "Speichern unter …": "💾",
    "Löschen": "🗑️",
    "Importieren …": "📥",
    "Exportieren …": "📤",
    "Standardfarben einsetzen": "🎨",
    "Farbprofile bearbeiten …": "🎨",
    # Dialoge
    "Übernehmen": "✅",
    "…": "📁",
    "Abbrechen": "✖️",
}

_cache = {}
_nach_text = None


def _tabelle():
    """Beschriftung in der aktuellen Sprache -> Emoji (nach dem Sprachwechsel neu aufgebaut)."""
    global _nach_text
    if _nach_text is None:
        _nach_text = {}
        for de, sym in SYMBOLE.items():
            _nach_text[de] = sym
            _nach_text[T(de)] = sym
    return _nach_text


def symbol(text):
    """Emoji für eine Beschriftung (oder None). „&“-Kürzel werden ignoriert."""
    return _tabelle().get((text or "").replace("&", "").strip())


def icon(zeichen, groesse=64):
    """Emoji als QIcon (farbig gerendert, zwischengespeichert)."""
    if zeichen not in _cache:
        pm = QtGui.QPixmap(groesse, groesse)
        pm.fill(QtCore.Qt.transparent)
        p = QtGui.QPainter(pm)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        p.setRenderHint(QtGui.QPainter.TextAntialiasing)
        f = QtGui.QFont(SCHRIFT)
        f.setPixelSize(int(groesse * 0.8))
        p.setFont(f)
        p.drawText(pm.rect(), QtCore.Qt.AlignCenter, zeichen)
        p.end()
        _cache[zeichen] = QtGui.QIcon(pm)
    return _cache[zeichen]


class Symbolgeber(QtCore.QObject):
    """Ereignisfilter für die ganze Anwendung: Knöpfe und Menüeinträge bekommen ihr Symbol."""

    def eventFilter(self, obj, ev):
        t = ev.type()
        if t == QtCore.QEvent.Paint and isinstance(obj, QtWidgets.QPushButton):
            self._knopf(obj)
        elif t == QtCore.QEvent.Show and isinstance(obj, QtWidgets.QMenu):
            for a in obj.actions():
                self._aktion(a)
        elif t == QtCore.QEvent.Show and isinstance(obj, QtWidgets.QMenuBar):
            for a in obj.actions():
                if a.menu() is not None:
                    for b in a.menu().actions():
                        self._aktion(b)
        return False

    @staticmethod
    def _knopf(b):
        text = b.text()
        if b.property("_sym_text") == text:              # schon erledigt
            return
        b.setProperty("_sym_text", text)
        z = symbol(text)
        if z is not None:
            b.setIcon(icon(z))
            b.setProperty("_sym_von_uns", True)
        elif b.property("_sym_von_uns"):                 # Beschriftung gewechselt, kein Symbol mehr dafür
            b.setIcon(QtGui.QIcon())
            b.setProperty("_sym_von_uns", False)

    @staticmethod
    def _aktion(a):
        if a.isSeparator() or not a.icon().isNull():
            return
        z = symbol(a.text())
        if z is not None:
            a.setIcon(icon(z))


def einrichten(app):
    """Einmal beim Start: Filter für alle Fenster installieren."""
    geber = Symbolgeber(app)
    app.installEventFilter(geber)
    return geber
