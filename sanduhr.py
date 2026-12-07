"""
Animierte Sanduhr als Hinweis „wird berechnet“ – liegt als kleines Feld über einer Ansicht.

Der Sand rieselt von oben nach unten, danach dreht sich die Uhr um und es beginnt von vorn. Die Animation läuft
nur, solange die Sanduhr sichtbar ist.
"""

import math

from PySide6 import QtCore, QtGui, QtWidgets


class Sanduhr(QtWidgets.QWidget):
    GROESSE = 46
    TAKT = 40                    # ms je Bild
    RIESELN = 1.6                # s, bis der Sand unten ist
    DREHEN = 0.4                 # s für das Umdrehen

    def __init__(self, eltern, tooltip=""):
        super().__init__(eltern)
        self.setFixedSize(self.GROESSE, self.GROESSE)
        self.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents)
        if tooltip:
            self.setToolTip(tooltip)
        self.zeit = 0.0
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self._weiter)
        self.hide()

    # sichtbar = animiert
    def showEvent(self, e):
        self.zeit = 0.0
        self.timer.start(self.TAKT)
        self.raise_()
        super().showEvent(e)

    def hideEvent(self, e):
        self.timer.stop()
        super().hideEvent(e)

    def adjustSize(self):            # wie beim früheren Textfeld aufrufbar; Größe ist fest
        pass

    def _weiter(self):
        self.zeit = (self.zeit + self.TAKT / 1000) % (self.RIESELN + self.DREHEN)
        self.update()

    def paintEvent(self, e):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        g = self.GROESSE
        p.setPen(QtCore.Qt.NoPen)
        p.setBrush(QtGui.QColor(0, 0, 0, 150))
        p.drawRoundedRect(QtCore.QRectF(0, 0, g, g), 8, 8)

        if self.zeit < self.RIESELN:
            anteil, winkel = self.zeit / self.RIESELN, 0.0
        else:
            anteil = 1.0
            t = (self.zeit - self.RIESELN) / self.DREHEN
            winkel = 180.0 * (0.5 - 0.5 * math.cos(math.pi * t))          # sanft beschleunigen und bremsen
        p.translate(g / 2, g / 2)
        p.rotate(winkel)

        b, h = g * 0.26, g * 0.34                  # halbe Breite / halbe Höhe des Glases
        hals = g * 0.035
        glas = QtGui.QPainterPath()
        glas.moveTo(-b, -h)
        glas.lineTo(b, -h)
        glas.lineTo(hals, 0)
        glas.lineTo(b, h)
        glas.lineTo(-b, h)
        glas.lineTo(-hals, 0)
        glas.closeSubpath()

        sand = QtGui.QColor(240, 190, 90)
        p.save()
        p.setClipPath(glas)
        p.setBrush(sand)
        # oben: Sand sinkt von der Mitte des Kolbens zum Hals; unten: Haufen wächst vom Boden
        oben = h * (1 - anteil)                    # Höhe des Sandes im oberen Kolben (bis zum Hals)
        if oben > 0.5:
            p.drawRect(QtCore.QRectF(-b, -oben, 2 * b, oben))
        unten = h * 0.85 * anteil
        if unten > 0.5:
            haufen = QtGui.QPainterPath()
            haufen.moveTo(-b, h)
            haufen.lineTo(b, h)
            haufen.lineTo(b, h - unten * 0.7)
            haufen.quadTo(0, h - unten * 1.3, -b, h - unten * 0.7)
            haufen.closeSubpath()
            p.drawPath(haufen)
        if 0.0 < anteil < 1.0:                     # rieselnder Faden
            p.drawRect(QtCore.QRectF(-0.8, 0, 1.6, h - unten * 0.9))
        p.restore()

        p.setBrush(QtCore.Qt.NoBrush)
        p.setPen(QtGui.QPen(QtGui.QColor(235, 235, 240), 1.6))
        p.drawPath(glas)
        p.setPen(QtGui.QPen(QtGui.QColor(235, 235, 240), 2.4, QtCore.Qt.SolidLine, QtCore.Qt.RoundCap))
        p.drawLine(QtCore.QPointF(-b - 3, -h), QtCore.QPointF(b + 3, -h))      # Deckel und Boden
        p.drawLine(QtCore.QPointF(-b - 3, h), QtCore.QPointF(b + 3, h))
        p.end()
