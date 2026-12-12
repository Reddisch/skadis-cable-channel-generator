"""
Verbindung zwischen der Anordnung (anordnung.py) und der VR-Ansicht (vr_ansicht.py --port …).

Die Anordnung öffnet einen TCP-Server nur auf 127.0.0.1; die VR-Ansicht verbindet sich. Nachrichten sind
JSON-Zeilen (UTF-8). Dreiecksnetze gehen als .npz-Dateien in einem eigenen Temp-Ordner, in der Nachricht steht
nur der Pfad.

Anordnung -> VR:
    {"typ": "platte", "datei", "box": [x0, y0, x1, y1]}    Lochplatte (+ Kappen) und Verbinder-Netz
    {"typ": "variante", "id", "datei"}                       Netze einer Teil-Variante (u, d, a) + Verbinderlagen
    {"typ": "szene", "teile": [...], "menue": {...}}         Lage, Umriss, Auswahl, Warnungen aller Teile
    {"typ": "zeichnung", ...}                                Vorschau des gezeichneten Kanals
    {"typ": "plan", ...}                                     Vorschau „Verlauf planen“ (Teile, Gehäuse, Linien)
    {"typ": "meldung", "text"}
VR -> Anordnung:
    {"cmd": "waehlen", "id"}, {"cmd": "ziehen_start", "id"}, {"cmd": "ziehen", "id", "x", "y"},
    {"cmd": "abgelegt", "id"}, {"cmd": "aktion", "name"}, {"cmd": "neu", "params"},
    {"cmd": "zeichnen", "art": start|weiter|zeige|ende, "x", "y", "radieren"}, {"cmd": "zeichnen_aktion", "name"},
    {"cmd": "planen", "art": klick|zeige, "x", "y", "loeschen"}, {"cmd": "planen_aktion", "name"}
    (Planen: der Laser wirkt wie die Maus im Planfenster – die Klicks gehen an dessen Zeichenfläche)
Alle Änderungen laufen über dieselben Funktionen wie die Knöpfe im Fenster; der Bildschirm zeigt sie mit.
"""

import hashlib
import json
import os
import shutil
import tempfile

import numpy as np
from PySide6 import QtCore, QtNetwork

import skadis
import skadis_gui as gui
from i18n import T

RASTER = skadis.RASTER


class VRSteuerung(QtCore.QObject):
    def __init__(self, fenster):
        super().__init__(fenster)
        self.a = fenster
        self.server = QtNetwork.QTcpServer(self)
        self.server.listen(QtNetwork.QHostAddress.LocalHost, 0)
        self.server.newConnection.connect(self._verbunden)
        self.sock = None
        self.puffer = b""
        self.gesendet = set()            # Varianten, deren Netze die VR-Ansicht schon hat
        self.platte_key = None
        self.verlauf = []                # Rückgängig (nur Änderungen aus VR): gespeicherte Anordnungen
        self.ordner = tempfile.mkdtemp(prefix="skadis_vr_")
        self.zieh_teil = None
        self.timer = QtCore.QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(0)
        self.timer.timeout.connect(self.senden)
        self._ids = 0

    @property
    def port(self):
        return self.server.serverPort()

    def beenden(self):
        self.timer.stop()
        if self.sock is not None:
            self.sock.abort()
            self.sock = None
        self.server.close()
        shutil.rmtree(self.ordner, ignore_errors=True)

    # ------------------------------------------------------------------ Verbindung
    def _verbunden(self):
        sock = self.server.nextPendingConnection()
        if sock is None:
            return
        if self.sock is not None:            # neue Laufzeit probiert (siehe vr_ansicht.run_with_runtimes)
            self.sock.abort()
        self.sock = sock
        self.puffer = b""
        self.gesendet.clear()
        self.platte_key = None
        sock.readyRead.connect(self._lesen)
        sock.disconnected.connect(lambda s=sock: self._getrennt(s))
        self.senden()

    def _getrennt(self, sock):
        if sock is self.sock:
            self.sock = None

    def _schicke(self, d):
        if self.sock is not None:
            self.sock.write((json.dumps(d, ensure_ascii=False) + "\n").encode("utf-8"))

    def meldung(self, text):
        self._schicke({"typ": "meldung", "text": text})

    def planen(self):
        """Stand demnächst schicken (mehrere Änderungen hintereinander werden zusammengefasst)."""
        if self.sock is not None:
            self.timer.start()

    # ------------------------------------------------------------------ Anordnung -> VR
    def _datei(self, name, **arrays):
        pfad = os.path.join(self.ordner, name + ".npz")
        np.savez(pfad, **arrays)
        return pfad

    def _tid(self, t):
        if not hasattr(t, "vr_id"):
            self._ids += 1
            t.vr_id = self._ids
        return t.vr_id

    def _teil(self, tid):
        return next((t for t in self.a.teile if getattr(t, "vr_id", None) == tid), None)

    def senden(self):
        if self.sock is None:
            return
        a = self.a
        import anordnung
        sp, ze = a.verbund_groesse()
        dicke = a.dicke()
        key = (json.dumps(a.platten), tuple(a.kappen), dicke)
        if key != self.platte_key:
            self.platte_key = key
            rand = anordnung.verbund_rand(a.platten)
            with skadis.CAD_LOCK:
                vv, vt = gui.netz(skadis.verbinder([(0.0, 0.0)], dicke))
                av, at = gui.netz(skadis.abdeckung([(0.0, 0.0)], dicke))
            n = len(self.gesendet) + len(a.teile) + 1
            pfad = self._datei(f"platte_{n}_{sp}x{ze}", platte_v=a.platten_daten[0].astype(np.float32),
                               platte_t=a.platten_daten[1].astype(np.int32), verbinder_v=vv.astype(np.float32),
                               verbinder_t=vt.astype(np.int32), abdeckung_v=av.astype(np.float32),
                               abdeckung_t=at.astype(np.int32))
            self._schicke({"typ": "platte", "datei": pfad,
                           "box": [-rand, -rand, sp * RASTER + rand, ze * RASTER + rand]})
        teile = []
        for t in a.teile:
            vid = None
            d = a.varianten.get(t.variante) if t.variante is not None else None
            if d is not None and "fehler" not in d:
                vid = hashlib.sha1(repr(t.variante).encode()).hexdigest()[:16]
                if vid not in self.gesendet:
                    self.gesendet.add(vid)
                    pfad = self._datei("v_" + vid, u_v=d["netz_u"][0], u_t=d["netz_u"][1], d_v=d["netz_d"][0],
                                       d_t=d["netz_d"][1], a_v=d["netz_a"][0], a_t=d["netz_a"][1],
                                       pts=np.array(d["pts"], float).reshape(-1, 2))
                    self._schicke({"typ": "variante", "id": vid, "datei": pfad})
            teile.append(dict(id=self._tid(t), v=vid, x=t.x, y=t.y, rechteck=anordnung.grundriss(t.params),
                              tiefe=float(t.params.get("tiefe", 25)), warn=bool(t.warnung or t.fehler),
                              gewaehlt=t is a.gewaehlt, art=t.params.get("art"),
                              pts=[list(map(float, q)) for q in a.sichtbare_pts(t)]))     # ohne Stoßkanten
        import farben
        f = farben.fuer_vr()
        if f != getattr(self, "farben_gesendet", None):
            self.farben_gesendet = f
            self._schicke({"typ": "farben", "farben": f})
        self._schicke({"typ": "szene", "teile": teile, "menue": self._menue()})
        self._zeichnung_senden()
        self._plan_senden()

    def _menue(self):
        """Inhalt des VR-Menüs, der von der Anordnung kommt."""
        a = self.a
        import anordnung
        t = a.gewaehlt
        auswahl = None
        if t is not None and t in a.teile:
            auswahl = dict(name=f"{T(gui.ART_NAME.get(t.params['art'], t.params['art']))} – "
                                f"{anordnung.teil_name(t.params)}", warnungen=[])
            if t.variante is not None:
                auswahl["lage"] = a._lage_text(t) + " " + T("(gezählt von oben links)")
                hx, hy = t.variante[1:]
                text = gui.lage_beschreibung(*gui.kanonischer_versatz(-hx, -hy))
                auswahl["lochlage"] = T("Lochlage: ") + (text or T("Standardlage"))
            for w in (t.fehler, t.warnung):
                if w:
                    auswahl["warnungen"] += [x.strip() for x in w.split(";") if x.strip()]
        return dict(auswahl=auswahl, schritt=int(a.schritt.currentData()), rueckgaengig=bool(self.verlauf),
                    rechnet=bool(a.angefragt) or any(t.variante is None and not t.fehler for t in a.teile),
                    kappen=a.befestigung.isChecked(), kappen_moeglich=any((p["sp"], p["ze"]) in anordnung.BEFESTIGUNG for p in a.platten),
                    zeichnen=self._zeichnen_info(), planen=self._plan_info(), farbprofile=self._farbprofile())

    @staticmethod
    def _farbprofile():
        import farben
        aktiv = farben.aktiv_name()
        return [dict(name=n, text=T(n) if n == farben.STANDARD_NAME else n, an=n == aktiv) for n in farben.namen()]

    def _zeichner(self):
        a = self.a
        if a.zeichner is None:
            import kanal_zeichnen
            a.zeichner = kanal_zeichnen.ZeichenFenster(a)       # unsichtbar; am Bildschirm über „Kanal zeichnen …“
        return a.zeichner

    def _zeichnen_info(self):
        z = self.a.zeichner
        if z is None:
            return dict(breite=2, raster=1)
        anzahl = {}
        for t in z.teile:
            anzahl[t["art"]] = anzahl.get(t["art"], 0) + 1
        namen = (("kanal", "Kabelkanal (gerade)"), ("winkel", "Kanal-Winkel"), ("t_stueck", "Kanal-T-Stück"),
                 ("kreuz", "Kanal-Kreuzung"))
        teile = ", ".join(f"{anzahl[k]} × {T(text)}" for k, text in namen if k in anzahl)
        return dict(breite=z.breite.value(), raster=z.schritt(), anzahl=len(z.zellen),
                    zusammenfassung=(T("{n} Teile").format(n=len(z.teile)) + ": " + teile) if teile else "",
                    bett=z.bett_info.text(),
                    konflikt=T("Rot markierte Teile passen so nicht – anders zeichnen.") if z.konflikte else "",
                    rueckgaengig=bool(z.verlauf), uebernehmen=bool(z.teile) and not z.konflikte)

    def _zeichnung_senden(self):
        z = self.a.zeichner
        if z is None:
            return
        E = RASTER / 2
        teile = [dict(art=t["art"], rot=n in z.konflikte,
                      form=[[c0 * E, r0 * E, (c1 + 1) * E, (r1 + 1) * E] for c0, r0, c1, r1 in t["form"]])
                 for n, t in enumerate(z.teile)]
        B = 2 * z.breite.value()
        maus = None
        if getattr(self, "maus", None) is not None:
            i, j = self.maus
            maus = [i * E, (j - B + 1) * E, (i + B) * E, (j + 1) * E]
        self._schicke({"typ": "zeichnung", "teile": teile, "maus": maus,
                       "punkte": [[(i + B / 2) * E, (j - B / 2 + 1) * E] for i, j in z.zellen]})

    # ------------------------------------------------------------------ VR -> Anordnung
    def _lesen(self):
        if self.sock is None:
            return
        self.puffer += bytes(self.sock.readAll())
        while b"\n" in self.puffer:
            zeile, self.puffer = self.puffer.split(b"\n", 1)
            try:
                self._befehl(json.loads(zeile.decode("utf-8")))
            except Exception as e:  # noqa: BLE001 – ein falscher Befehl darf die Anordnung nicht beenden
                import traceback
                traceback.print_exc()
                self.meldung(T("Fehler: {e}").format(e=e))
        self.planen()

    def _merken(self):
        self.verlauf.append(json.dumps(self.a._daten()))
        del self.verlauf[:-50]

    def _befehl(self, c):
        a = self.a
        cmd = c.get("cmd")
        if cmd == "waehlen":
            a.waehlen(self._teil(c.get("id")))
        elif cmd == "ziehen_start":
            self._merken()
            self.zieh_teil = self._teil(c.get("id"))
            if self.zieh_teil is not None:
                a.waehlen(self.zieh_teil)
        elif cmd == "ziehen":
            t = self._teil(c.get("id"))
            if t is not None and t.variante is not None:
                a.ziehen(t, float(c["x"]), float(c["y"]))
        elif cmd == "abgelegt":
            t = self._teil(c.get("id"))
            if t is not None:
                a.abgelegt(t)
            self.zieh_teil = None
        elif cmd == "aktion":
            self._aktion(c.get("name", ""))
        elif cmd == "neu":
            self._merken()
            import anordnung
            a.hinzufuegen({**anordnung.grund_params(a.editor), **c["params"]})
        elif cmd == "zeichnen":
            self._zeichnen(c)
        elif cmd == "zeichnen_aktion":
            self._zeichnen_aktion(c.get("name", ""))
        elif cmd == "planen":
            self._planen(c)
        elif cmd == "planen_aktion":
            self._planen_aktion(c.get("name", ""))
        elif cmd == "platte_deckend":                   # Wahl merken: gilt beim nächsten Start der VR-Ansicht
            self.a.settings.setValue("vr_platte_deckend", "true" if c.get("an") else "false")
        elif cmd == "farbprofil":
            import farben
            if c.get("name") in farben.namen():
                farben.setze_aktiv(c["name"])          # Anordnung, Editor und VR folgen über farben.melder

    def _aktion(self, name):
        a = self.a
        bewegung = {"links": (-1, 0), "rechts": (1, 0), "hoch": (0, 1), "runter": (0, -1)}
        if name in bewegung:
            if a.gewaehlt is not None:
                self._merken()
                a.schieben(*bewegung[name])
        elif name in ("drehen_uzs", "drehen_gegen"):
            if a.gewaehlt is not None:
                self._merken()
                a.drehen(name == "drehen_uzs")
        elif name == "duplizieren":
            if a.gewaehlt is not None:
                self._merken()
                a.duplizieren()
        elif name == "entfernen":
            if a.gewaehlt is not None:
                self._merken()
                a.entfernen()
        elif name == "rueckgaengig":
            if self.verlauf:
                a._aus_daten(json.loads(self.verlauf.pop()))
        elif name == "abwaehlen":
            a.waehlen(None)
        elif name in ("schritt_ganz", "schritt_halb"):
            a.schritt.setCurrentIndex(a.schritt.findData(20.0 if name == "schritt_ganz" else 10.0))
        elif name == "kappen":
            if a.befestigung.isEnabled():
                a.befestigung.toggle()

    def _zeichnen(self, c):
        import kanal_zeichnen as kz
        z = self._zeichner()
        art = c.get("art")
        if art == "ende":
            self.fuehrung = None
            return
        if c.get("x") is None:
            self.maus = None
            self._zeichnung_senden()
            return
        sp, ze = z.platte_groesse()
        p = kz.anker_mm(float(c["x"]), float(c["y"]), sp, ze, 2 * z.breite.value(), z.schritt())
        radieren = bool(c.get("radieren"))
        if art == "zeige":
            if p != getattr(self, "maus", None):
                self.maus = p
                self._zeichnung_senden()
            return
        if art == "start" or z.flaeche.letztes is None:
            z.merken()
            punkte = [p]
            self.fuehrung = kz.Fuehrung(p, 2 * z.breite.value())     # hält Zeile / Spalte beim Ziehen
        else:
            if getattr(self, "fuehrung", None) is None:
                self.fuehrung = kz.Fuehrung(z.flaeche.letztes, 2 * z.breite.value())
            punkte, p = self.fuehrung.weiter(p)
            if not punkte or p == z.flaeche.letztes:
                if p != getattr(self, "maus", None):
                    self.maus = p
                    self._zeichnung_senden()
                return
        self.maus = p
        if radieren:
            for q in punkte:
                z.flaeche._radieren(q)
        else:
            z.hinzu(punkte)
        z.flaeche.letztes = p
        z.neu_berechnen()

    def _zeichnen_aktion(self, name):
        z = self._zeichner()
        if name == "rueckgaengig":
            z.rueckgaengig()
        elif name == "leeren":
            z.leeren()
        elif name == "uebernehmen":
            if z.teile and not z.konflikte:
                self._merken()
                z.uebernehmen()
        elif name in ("breite:+1", "breite:-1"):
            z.breite.setValue(z.breite.value() + (1 if name.endswith("+1") else -1))
        elif name in ("raster_ganz", "raster_halb"):
            z.raster.setCurrentIndex(z.raster.findData(2 if name == "raster_ganz" else 1))
        z.neu_berechnen()

    # ------------------------------------------------------------------ Verlauf planen (kanal_plan.PlanFenster)
    def _planer(self):
        a = self.a
        if a.planer is None:
            import kanal_plan
            a.planer = kanal_plan.PlanFenster(a)                # unsichtbar; am Bildschirm über „Verlauf planen …“
        if not getattr(a.planer, "_vr_meldungen", False):     # Hinweise des Fensters (Statuszeile) auch in VR
            a.planer._vr_meldungen = True
            a.planer.statusBar().messageChanged.connect(lambda text: text and self.meldung(text))
        return a.planer

    def _plan_info(self):
        pl = self.a.planer
        if pl is None:
            return dict(modus="kanal", breite=2, raster=1, tiefe=40, platine=None)
        import skadis
        anzahl = {}
        for t in pl.teile:
            anzahl[t["art"]] = anzahl.get(t["art"], 0) + 1
        namen = (("kanal", "Kabelkanal (gerade)"), ("winkel", "Kanal-Winkel"), ("t_stueck", "Kanal-T-Stück"),
                 ("kreuz", "Kanal-Kreuzung"), ("gehaeuse", "Gehäuse"))
        teile = ", ".join(f"{anzahl[k]} × {T(text)}" for k, text in namen if k in anzahl)
        warn = list(dict.fromkeys(pl.gehaeuse_meldungen))
        if pl.konflikte and not warn:
            warn.append(T("Rot markierte Teile passen so nicht – anders zeichnen."))
        p = pl.platine()
        f = pl.flaeche
        return dict(modus="gehaeuse" if pl.gehaeuse_modus() else "kanal", breite=pl.breite.value(),
                    raster=pl.schritt(), tiefe=pl.gehaeuse_tiefe.value(),
                    platine=T(skadis.PLATINEN[p["vorlage"]][0]) if p else None,
                    drehung=pl.pl_drehung.currentData(),
                    zusammenfassung=(T("{n} Teile").format(n=len(pl.teile)) + ": " + teile) if teile else "",
                    bett=pl.bett_info.text(), warnungen=warn,
                    ersetzt=len(pl.betroffen), linie_offen=f.start is not None, umriss=len(f.poly),
                    leer=not (pl.linien or pl.gehaeuse), rueckgaengig=bool(pl.verlauf),
                    uebernehmen=bool(pl.teile) and not pl.konflikte)

    @staticmethod
    def _dreiecke(poly):
        """Einfaches Polygon in Dreiecke zerlegen (Ohren abschneiden) – für die gefüllten Gehäuse in VR."""
        pts = list(poly)
        if sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1])) < 0:
            pts.reverse()
        out = []

        def kreuz(a, b, c):
            return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
        schutz = 0
        while len(pts) > 3 and schutz < 1000:
            schutz += 1
            for i in range(len(pts)):
                a, b, c = pts[i - 1], pts[i], pts[(i + 1) % len(pts)]
                if kreuz(a, b, c) <= 1e-9:
                    continue
                if any(kreuz(a, b, q) >= 0 and kreuz(b, c, q) >= 0 and kreuz(c, a, q) >= 0
                       for q in pts if q not in (a, b, c)):
                    continue
                out.append((a, b, c))
                del pts[i]
                break
            else:
                break
        if len(pts) == 3:
            out.append(tuple(pts))
        return out

    def _plan_senden(self):
        pl = self.a.planer
        if pl is None or self.sock is None:
            return
        import kanal_plan
        E = RASTER / 2
        f = pl.flaeche
        teile = []
        for n, t in enumerate(pl.teile):
            rot = n in pl.konflikte
            if t["art"] == "gehaeuse":
                poly = [(x * E, y * E) for x, y in t["poly"]]
                d = dict(art="gehaeuse", rot=rot, dreiecke=[[list(p) for p in tri] for tri in self._dreiecke(poly)],
                         umriss=[list(p) for p in poly])
                if t.get("platine"):
                    (x0, y0, x1, y1), bolzen = t["platine"]
                    d["platine"] = [x0, y0, x1, y1]
                    d["bolzen"] = [list(b) for b in bolzen]
                teile.append(d)
            else:
                teile.append(dict(art=t["art"], rot=rot, form=[[c0 * E, r0 * E, (c1 + 1) * E, (r1 + 1) * E]
                                                               for c0, r0, c1, r1 in t["form"]]))
        linien = [[a[0] * E, a[1] * E, b[0] * E, b[1] * E] for (a, b, *_) in pl.linien]
        ersetzt = [[a[0] * E, a[1] * E, b[0] * E, b[1] * E] for _, segs in pl.betroffen for (a, b, *_) in segs]
        ziel = f.ziel()
        gehaeuse = pl.gehaeuse_modus()
        anfang = (f.poly[-1] if f.poly else None) if gehaeuse else f.start
        self._schicke({"typ": "plan", "teile": teile, "linien": linien, "ersetzt": ersetzt,
                       "modus": "gehaeuse" if gehaeuse else "kanal",
                       "umriss": [[x * E, y * E] for x, y in f.poly],
                       "anfang": [anfang[0] * E, anfang[1] * E] if anfang is not None else None,
                       "ziel": [ziel[0] * E, ziel[1] * E] if ziel is not None else None,
                       "schliessen": bool(gehaeuse and ziel is not None and len(f.poly) >= 2 and
                                          kanal_plan.richtung_ok(ziel, f.poly[0]))})

    def _maus(self, art, x, y, rechts=False):
        """Laser auf der Platte (mm) -> Mausereignis der Planfläche, wie ein Klick am Bildschirm."""
        from PySide6 import QtGui
        f = self._planer().flaeche
        pos = f.px(x, y)
        if art == "zeige":
            ev = QtGui.QMouseEvent(QtCore.QEvent.MouseMove, pos, pos, QtCore.Qt.NoButton, QtCore.Qt.NoButton,
                                   QtCore.Qt.NoModifier)
            f.mouseMoveEvent(ev)
        else:
            knopf = QtCore.Qt.RightButton if rechts else QtCore.Qt.LeftButton
            ev = QtGui.QMouseEvent(QtCore.QEvent.MouseButtonPress, pos, pos, knopf, knopf, QtCore.Qt.NoModifier)
            f.mousePressEvent(ev)

    def _planen(self, c):
        pl = self._planer()
        if c.get("x") is None:
            if pl.flaeche.maus is not None:
                pl.flaeche.maus = None
                self._plan_senden()
            return
        x, y = float(c["x"]), float(c["y"])
        if c.get("art") == "zeige":
            vorher = pl.flaeche.maus
            self._maus("zeige", x, y)
            if pl.flaeche.maus != vorher:
                self._plan_senden()
            return
        self._maus("zeige", x, y)
        self._maus("klick", x, y, rechts=bool(c.get("loeschen")))
        self._plan_senden()
        self.planen()

    def _planen_aktion(self, name):
        import skadis
        pl = self._planer()
        f = pl.flaeche
        if name == "rueckgaengig":
            pl.rueckgaengig()
        elif name == "leeren":
            pl.leeren()
        elif name == "uebernehmen":
            if pl.teile and not pl.konflikte:
                self._merken()
                pl.uebernehmen()
        elif name in ("kanal", "gehaeuse"):
            (pl.modus_gehaeuse if name == "gehaeuse" else pl.modus_kanal).setChecked(True)
        elif name in ("breite:+1", "breite:-1"):
            pl.breite.setValue(pl.breite.value() + (1 if name.endswith("+1") else -1))
        elif name in ("raster_ganz", "raster_halb"):
            pl.raster.setCurrentIndex(pl.raster.findData(2 if name == "raster_ganz" else 1))
        elif name in ("gtiefe:+1", "gtiefe:-1"):
            pl.gehaeuse_tiefe.setValue(pl.gehaeuse_tiefe.value() + (5 if name.endswith("+1") else -5))
        elif name in ("platine:+1", "platine:-1"):          # aus -> Vorlagen der Reihe nach -> aus
            keys = [k for k in skadis.PLATINEN if k != "eigen"]
            jetzt = pl.pl_vorlage.currentData() if pl.pl_gruppe.isChecked() else None
            liste = [None] + keys
            i = liste.index(jetzt) if jetzt in liste else 0
            neu = liste[(i + (1 if name.endswith("+1") else -1)) % len(liste)]
            pl.pl_gruppe.setChecked(neu is not None)
            if neu is not None:
                pl.pl_vorlage.setCurrentIndex(pl.pl_vorlage.findData(neu))
        elif name == "drehung":
            pl.pl_drehung.setCurrentIndex((pl.pl_drehung.currentIndex() + 1) % pl.pl_drehung.count())
        elif name == "linie_ende":
            f.start = None
        elif name == "punkt_zurueck":
            if f.poly:
                f.poly.pop()
        elif name == "umriss_schliessen":
            if f.poly:
                f._umriss_schliessen()
        pl.neu_berechnen()
        self._plan_senden()
