"""
Handmenü der VR-Anordnung: wird mit Pillow als Bild gezeichnet (große Schrift, große Knöpfe für den Laser)
und als Textur über der linken Hand angezeigt. Ohne OpenGL/OpenXR – lässt sich auch ohne Brille testen:
    python vr_menue.py      -> speichert je Seite ein PNG in %TEMP%

zeichne(zustand, hover) -> (Bild, Knöpfe); Knöpfe = [((x0, y0, x1, y1), aktion)] in Bildpunkten (oben links 0, 0).
Aktionen sind Texte wie "seite:neu", "app:links", "neu:breite:+1", "zeichnen:uebernehmen", "ansicht:deckel".
"""

from PIL import Image, ImageDraw, ImageFont

from i18n import T

BREITE = 1000                     # Bildpunkte; das Menü ist in VR 28 cm breit -> ca. 0,28 mm je Bildpunkt
RAND = 28
ZEILE = 100                       # Höhe eines Knopfs
ABSTAND = 14
SCHRIFT = 42
KLEIN = 34

HG = (22, 24, 30, 238)
KNOPF = (58, 63, 76, 255)
KNOPF_HOVER = (84, 134, 205, 255)
KNOPF_AN = (46, 110, 190, 255)
KNOPF_AUS = (38, 40, 46, 255)
REITER_AN = (235, 158, 64, 255)
TEXT = (240, 242, 246, 255)
TEXT_GRAU = (125, 128, 136, 255)
TEXT_DUNKEL = (25, 25, 30, 255)
ROT = (236, 96, 84, 255)
ORANGE = (240, 170, 70, 255)

SEITEN = (("bearbeiten", "Bearbeiten"), ("neu", "Neu"), ("zeichnen", "Zeichnen"), ("planen", "Planen"),
          ("ansicht", "Ansicht"))

# Neue Teile: Arten und Richtungen (Anzeige-Texte)
ARTEN = (("kanal", "Kabelkanal"), ("winkel", "Winkel"), ("t_stueck", "T-Stück"), ("kreuz", "Kreuzung"),
         ("gehaeuse", "Gehäuse"))
RICHTUNGEN = {"kanal": (("vertikal", "senkrecht"), ("horizontal", "waagerecht")),
              "winkel": (("unten_rechts", "┌  unten + rechts"), ("unten_links", "┐  unten + links"),
                         ("oben_rechts", "└  oben + rechts"), ("oben_links", "┘  oben + links")),
              "t_stueck": (("unten", "┬  Abzweig unten"), ("oben", "┴  Abzweig oben"),
                           ("rechts", "├  Abzweig rechts"), ("links", "┤  Abzweig links"))}

_fonts = {}
SYMBOLE = set("┌┐└┘┬┴├┤⚠↺↻←→↑↓")      # Zeichen, die Segoe UI nicht hat -> Segoe UI Symbol


def _font(groesse, fett=False):
    k = (groesse, fett)
    if k not in _fonts:
        for name in (("segoeuib.ttf", "arialbd.ttf") if fett else ("segoeui.ttf", "arial.ttf")):
            try:
                _fonts[k] = ImageFont.truetype(name, groesse)
                break
            except OSError:
                continue
        else:
            _fonts[k] = ImageFont.load_default()
    return _fonts[k]


def _symbol_font(groesse):
    """Schrift mit den Kastenzeichen ┌ ┬ … (Segoe UI hat sie nicht immer)."""
    k = ("sym", groesse)
    if k not in _fonts:
        for name in ("seguisym.ttf", "consola.ttf", "segoeui.ttf"):
            try:
                _fonts[k] = ImageFont.truetype(name, groesse)
                break
            except OSError:
                continue
        else:
            _fonts[k] = ImageFont.load_default()
    return _fonts[k]


def neu_standard():
    return dict(art="kanal", richtung="vertikal", breite=2, laenge=100, tiefe=25, av=20, ah=20)


def neu_params(n):
    """Einstellungen der Seite „Neu“ -> Teilparameter (wie im Teil-Editor)."""
    art, b, lg = n["art"], int(n["breite"]), float(n["laenge"])
    p = dict(art=art, richtung=n["richtung"] if art in RICHTUNGEN else None, tiefe=float(n["tiefe"]),
             abgang_v=0.0, abgang_h=0.0)
    if art == "kanal" and n["richtung"] == "horizontal":
        p.update(spalten=max(1, int(round(lg / 20))), hoehe=float(b * 20))
    elif art in ("winkel", "t_stueck", "kreuz"):
        p.update(spalten=b, hoehe=float(b * 20), abgang_v=float(n["av"]), abgang_h=float(n["ah"]))
    else:
        p.update(spalten=b, hoehe=lg)
    return p


def neu_aendern(n, feld, schritt):
    """Wert der Seite „Neu“ um einen Schritt ändern (schritt = +1 / -1)."""
    n = dict(n)
    if feld == "art":
        arten = [a for a, _ in ARTEN]
        n["art"] = arten[(arten.index(n["art"]) + schritt) % len(arten)]
        r = [x for x, _ in RICHTUNGEN.get(n["art"], ())]
        n["richtung"] = r[0] if r else None
        if n["art"] in ("winkel", "t_stueck", "kreuz"):
            n["breite"] = max(2, n["breite"])
    elif feld == "richtung":
        r = [x for x, _ in RICHTUNGEN.get(n["art"], ())]
        if r:
            n["richtung"] = r[(r.index(n["richtung"]) + schritt) % len(r)] if n["richtung"] in r else r[0]
    elif feld == "breite":
        mini = 2 if n["art"] in ("winkel", "t_stueck", "kreuz") else 1
        n["breite"] = min(20, max(mini, n["breite"] + schritt))
    elif feld == "laenge":
        n["laenge"] = min(1000, max(20, n["laenge"] + 20 * schritt))
    elif feld == "tiefe":
        n["tiefe"] = min(150, max(10, n["tiefe"] + 5 * schritt))
    elif feld in ("av", "ah"):
        n[feld] = min(400, max(0, n[feld] + 10 * schritt))
    return n


class _Leinwand:
    """Sammelt Zeichenbefehle und Knöpfe, die Höhe ergibt sich am Ende."""

    def __init__(self, hover):
        self.hover = hover
        self.y = RAND
        self.befehle = []
        self.knoepfe = []

    def knopf(self, x0, x1, h, text, aktion, an=False, gesperrt=False, fett=False, farbe=None, groesse=SCHRIFT,
              symbol=None):
        r = (x0, self.y, x1, self.y + h)
        if gesperrt:
            hg, tf = KNOPF_AUS, TEXT_GRAU
        elif farbe is not None:
            hg, tf = farbe, TEXT_DUNKEL
        elif aktion is not None and aktion == self.hover:
            hg, tf = KNOPF_HOVER, TEXT
        elif an:
            hg, tf = KNOPF_AN, TEXT
        else:
            hg, tf = KNOPF, TEXT
        if aktion is not None and aktion == self.hover and farbe is not None and not gesperrt:
            hg = tuple(min(255, c + 30) for c in hg[:3]) + (255,)
        self.befehle.append(("rect", r, hg))
        if symbol:
            self.befehle.append(("pfeil", r, symbol, tf))
        else:
            self.befehle.append(("text_mitte", r, text, tf, groesse, fett or an))
        if aktion is not None and not gesperrt:
            self.knoepfe.append((r, aktion))

    def reihe(self, teile, h=ZEILE):
        """teile: Liste von (Anteil, text, aktion, Optionen) – nebeneinander über die volle Breite."""
        gesamt = sum(t[0] for t in teile)
        x = RAND
        frei = BREITE - 2 * RAND - ABSTAND * (len(teile) - 1)
        for anteil, text, aktion, opt in teile:
            w = frei * anteil / gesamt
            if aktion == "-":                                    # nur Text (Beschriftung) in der Reihe
                self.befehle.append(("text_links", (x, self.y, x + w, self.y + h), text,
                                     opt.get("farbe", TEXT), opt.get("groesse", SCHRIFT), opt.get("fett", False)))
            else:
                self.knopf(int(x), int(x + w), h, text, aktion, **opt)
            x += w + ABSTAND
        self.y += h + ABSTAND

    def text(self, zeilen, groesse=SCHRIFT, farbe=TEXT, fett_erste=False):
        for i, z in enumerate(zeilen):
            if not z:
                continue
            f = farbe
            if isinstance(z, tuple):
                z, f = z
            for teil in _umbrechen(z, _font(groesse, fett_erste and i == 0), BREITE - 2 * RAND):
                self.befehle.append(("text", (RAND, self.y), teil, f, groesse, fett_erste and i == 0))
                self.y += int(groesse * 1.32)
        self.y += ABSTAND // 2

    def trenner(self):
        self.y += 4
        self.befehle.append(("linie", (RAND, self.y, BREITE - RAND, self.y)))
        self.y += ABSTAND + 4

    def wert(self, label, feld, wert_text, praefix, gesperrt=False):
        """Reihe: Beschriftung, [−], Wert, [+]."""
        self.reihe([(2.6, label, "-", {}),
                    (1, "−", None if gesperrt else f"{praefix}:{feld}:-1", {"gesperrt": gesperrt, "fett": True}),
                    (2.4, wert_text, "-", {"fett": True, "farbe": TEXT_GRAU if gesperrt else TEXT}),
                    (1, "+", None if gesperrt else f"{praefix}:{feld}:+1", {"gesperrt": gesperrt, "fett": True})])

    def bild(self):
        h = self.y + RAND - ABSTAND
        img = Image.new("RGBA", (BREITE, h), (0, 0, 0, 0))
        dr = ImageDraw.Draw(img)
        dr.rounded_rectangle((0, 0, BREITE - 1, h - 1), radius=36, fill=HG)
        for b in self.befehle:
            art = b[0]
            if art == "rect":
                dr.rounded_rectangle(b[1], radius=18, fill=b[2])
            elif art == "linie":
                dr.line(b[1], fill=(90, 94, 104, 255), width=3)
            elif art == "pfeil":
                x0, y0, x1, y1 = b[1]
                cx, cy, s = (x0 + x1) / 2, (y0 + y1) / 2, (y1 - y0) * 0.26
                pts = {"links": [(cx - s, cy), (cx + s * 0.8, cy - s), (cx + s * 0.8, cy + s)],
                       "rechts": [(cx + s, cy), (cx - s * 0.8, cy - s), (cx - s * 0.8, cy + s)],
                       "hoch": [(cx, cy - s), (cx - s, cy + s * 0.8), (cx + s, cy + s * 0.8)],
                       "runter": [(cx, cy + s), (cx - s, cy - s * 0.8), (cx + s, cy - s * 0.8)]}[b[2]]
                dr.polygon(pts, fill=b[3])
            elif art in ("text_mitte", "text_links"):
                (x0, y0, x1, y1), text, farbe, groesse, fett = b[1:]
                f = _font(groesse, fett)
                if any(c in SYMBOLE for c in text):
                    f = _symbol_font(groesse)
                text = _kuerzen(text, f, x1 - x0 - 16)
                w = dr.textlength(text, font=f)
                x = (x0 + x1 - w) / 2 if art == "text_mitte" else x0
                dr.text((x, (y0 + y1) / 2), text, font=f, fill=farbe, anchor="lm")
            elif art == "text":
                (x, y), text, farbe, groesse, fett = b[1:]
                f = _font(groesse, fett)
                if any(c in SYMBOLE for c in text):
                    f = _symbol_font(groesse)
                dr.text((x, y), text, font=f, fill=farbe)
        return img


def _umbrechen(text, font, breite):
    meas = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    zeilen, akt = [], ""
    for wort in text.split(" "):
        probe = (akt + " " + wort).strip()
        if meas.textlength(probe, font=font) <= breite or not akt:
            akt = probe
        else:
            zeilen.append(akt)
            akt = wort
    if akt:
        zeilen.append(akt)
    return zeilen


def _kuerzen(text, font, breite):
    meas = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    if meas.textlength(text, font=font) <= breite:
        return text
    while text and meas.textlength(text + "…", font=font) > breite:
        text = text[:-1]
    return text + "…"


def zeichne(z, hover=None):
    """z: Zustand (siehe vr_ansicht.VRAnordnung._menue_zustand). Rückgabe (PIL-Bild, Knöpfe)."""
    L = _Leinwand(hover)
    seite = z.get("seite", "bearbeiten")
    L.reihe([(1, T(text), f"seite:{k}", {"farbe": REITER_AN if k == seite else None, "fett": k == seite,
                                         "groesse": 33}) for k, text in SEITEN], h=92)
    getattr(_Seiten, seite)(L, z)
    if z.get("meldung"):
        L.trenner()
        L.text([(z["meldung"], ORANGE)], groesse=KLEIN)
    return L.bild(), L.knoepfe


class _Seiten:
    @staticmethod
    def bearbeiten(L, z):
        a = z.get("auswahl")
        if a:
            zeilen = [a["name"], a.get("lage", ""), a.get("lochlage", "")]
            zeilen += [("⚠ " + w, ROT) for w in a.get("warnungen", [])]
            L.text(zeilen, groesse=KLEIN, fett_erste=True)
        else:
            L.text([T("Kein Teil gewählt."), (T("Laser auf ein Teil richten und mit dem Trigger anklicken – "
                                                "gedrückt halten zum Ziehen."), TEXT_GRAU)], groesse=KLEIN)
        if z.get("rechnet"):
            L.text([(T("Teile werden berechnet …"), ORANGE)], groesse=KLEIN)
        gesperrt = not a
        L.reihe([(1.3, T("Schritt:"), "-", {}),
                 (1, T("ganz"), "app:schritt_ganz", {"an": z.get("schritt") == 20}),
                 (1, T("halb"), "app:schritt_halb", {"an": z.get("schritt") == 10})])
        L.reihe([(1, "", "app:links", {"symbol": "links", "gesperrt": gesperrt}),
                 (1, "", "app:hoch", {"symbol": "hoch", "gesperrt": gesperrt}),
                 (1, "", "app:runter", {"symbol": "runter", "gesperrt": gesperrt}),
                 (1, "", "app:rechts", {"symbol": "rechts", "gesperrt": gesperrt})])
        L.reihe([(1, T("↺ 90° links"), "app:drehen_gegen", {"gesperrt": gesperrt}),
                 (1, T("↻ 90° rechts"), "app:drehen_uzs", {"gesperrt": gesperrt})])
        L.reihe([(1, T("Duplizieren"), "app:duplizieren", {"gesperrt": gesperrt}),
                 (1, T("Entfernen"), "app:entfernen", {"gesperrt": gesperrt})])
        L.reihe([(1, T("Rückgängig"), "app:rueckgaengig", {"gesperrt": not z.get("rueckgaengig")}),
                 (1, T("Auswahl aufheben"), "app:abwaehlen", {"gesperrt": gesperrt})])

    @staticmethod
    def neu(L, z):
        n = z.get("neu") or neu_standard()
        art = n["art"]
        L.reihe([(2.6, T("Art:"), "-", {}), (1, "", "neu:art:-1", {"symbol": "links"}),
                 (2.4, T(dict(ARTEN)[art]), "-", {"fett": True}), (1, "", "neu:art:+1", {"symbol": "rechts"})])
        if art in RICHTUNGEN:
            L.reihe([(2.6, T("Richtung:"), "-", {}), (1, "", "neu:richtung:-1", {"symbol": "links"}),
                     (2.4, T(dict(RICHTUNGEN[art])[n["richtung"]]), "-", {"fett": True}),
                     (1, "", "neu:richtung:+1", {"symbol": "rechts"})])
        L.wert(T("Breite:"), "breite", T("{n} Spalten").format(n=n["breite"]), "neu")
        if art in ("winkel", "t_stueck", "kreuz"):
            L.wert(T("Abgang senkr.:"), "av", f"{n['av']:g} mm", "neu")
            L.wert(T("Abgang waagr.:"), "ah", f"{n['ah']:g} mm", "neu")
        else:
            L.wert(T("Höhe:") if art == "gehaeuse" else T("Länge:"), "laenge", f"{n['laenge']:g} mm", "neu")
        L.wert(T("Tiefe:"), "tiefe", f"{n['tiefe']:g} mm", "neu")
        L.reihe([(1, T("Auf die Platte setzen"), "neu:setzen", {"fett": True, "farbe": REITER_AN})], h=110)
        L.text([(T("Das Teil kommt auf einen freien Platz und wird ausgewählt – dann mit dem Laser an seine "
                   "Stelle ziehen."), TEXT_GRAU)], groesse=KLEIN)

    @staticmethod
    def zeichnen(L, z):
        d = z.get("zeichnen") or {}
        an = z.get("zeichnen_an", False)
        L.reihe([(1, T("Zeichnen: AN") if an else T("Zeichnen: AUS"), "zeichnen:an", {"an": an, "fett": True})],
                h=110)
        L.reihe([(1, T("Malen"), "zeichnen:malen", {"an": not z.get("radieren")}),
                 (1, T("Radieren"), "zeichnen:radieren", {"an": bool(z.get("radieren"))})])
        L.wert(T("Breite:"), "breite", T("{n} Spalten").format(n=d.get("breite", 2)), "zeichnen")
        L.reihe([(1.3, T("Raster:"), "-", {}),
                 (1, T("ganz"), "zeichnen:raster_ganz", {"an": d.get("raster") == 2}),
                 (1, T("halb"), "zeichnen:raster_halb", {"an": d.get("raster") == 1})])
        zeilen = [d.get("zusammenfassung") or T("Noch nichts gezeichnet.")]
        if d.get("bett"):
            zeilen.append((d["bett"], TEXT_GRAU))
        if d.get("konflikt"):
            zeilen.append(("⚠ " + d["konflikt"], ROT))
        L.text(zeilen, groesse=KLEIN)
        L.reihe([(1, T("Rückgängig"), "zeichnen:rueckgaengig", {"gesperrt": not d.get("rueckgaengig")}),
                 (1, T("Leeren"), "zeichnen:leeren", {"gesperrt": not d.get("anzahl")})])
        L.reihe([(1, T("Auf die Lochplatte übernehmen"), "zeichnen:uebernehmen",
                  {"gesperrt": not d.get("uebernehmen"), "farbe": REITER_AN if d.get("uebernehmen") else None,
                   "fett": True})], h=110)
        L.text([(T("Trigger gedrückt halten und über die Platte ziehen. Das Druckbett wird im Zeichenfenster "
                   "am Bildschirm eingestellt."), TEXT_GRAU)], groesse=KLEIN)

    @staticmethod
    def planen(L, z):
        """Verlauf planen: Kanal-Mittellinien und Gehäuse-Umrisse mit dem Laser klicken (wie im Planfenster)."""
        d = z.get("planen") or {}
        an = z.get("planen_an", False)
        geh = d.get("modus") == "gehaeuse"
        L.reihe([(1, T("Planen: AN") if an else T("Planen: AUS"), "planen:an", {"an": an, "fett": True})], h=110)
        L.reihe([(1, T("Kanal"), "planen:kanal", {"an": not geh}),
                 (1, T("Gehäuse-Umriss"), "planen:gehaeuse", {"an": geh})])
        L.reihe([(1, T("Setzen"), "planen:setzen", {"an": not z.get("plan_loeschen")}),
                 (1, T("Löschen"), "planen:loeschen", {"an": bool(z.get("plan_loeschen"))})])
        if geh:
            L.wert(T("Gehäusetiefe:"), "gtiefe", f"{d.get('tiefe', 40):g} mm", "planen")
            L.reihe([(1.5, T("Platine:"), "-", {}), (1, "", "planen:platine:-1", {"symbol": "links"}),
                     (3.5, d.get("platine") or T("keine"), "-", {"fett": True, "groesse": KLEIN}),
                     (1, "", "planen:platine:+1", {"symbol": "rechts"})])
            if d.get("platine"):
                L.reihe([(1.5, T("Drehung:"), "-", {}),
                         (5.5, f"{d.get('drehung', 0)}°  ↻", "planen:drehung", {})])
            L.reihe([(1, T("Punkt zurück"), "planen:punkt_zurueck", {"gesperrt": not d.get("umriss")}),
                     (1, T("Umriss schließen"), "planen:umriss_schliessen", {"gesperrt": d.get("umriss", 0) < 3})])
        else:
            L.wert(T("Breite:"), "breite", T("{n} Spalten").format(n=d.get("breite", 2)), "planen")
            L.reihe([(1.3, T("Raster:"), "-", {}),
                     (1, T("ganz"), "planen:raster_ganz", {"an": d.get("raster") == 2}),
                     (1, T("halb"), "planen:raster_halb", {"an": d.get("raster") == 1})])
            L.reihe([(1, T("Linie beenden"), "planen:linie_ende", {"gesperrt": not d.get("linie_offen")})])
        zeilen = [d.get("zusammenfassung") or T("Noch nichts gezeichnet.")]
        if d.get("bett"):
            zeilen.append((d["bett"], TEXT_GRAU))
        if d.get("ersetzt"):
            zeilen.append((T("{n} vorhandene Teile werden dabei neu aufgeteilt und ersetzt (gestrichelt).").format(
                n=d["ersetzt"]), ORANGE))
        zeilen += [("⚠ " + w, ROT) for w in d.get("warnungen", [])]
        L.text(zeilen, groesse=KLEIN)
        L.reihe([(1, T("Rückgängig"), "planen:rueckgaengig", {"gesperrt": not d.get("rueckgaengig")}),
                 (1, T("Leeren"), "planen:leeren", {"gesperrt": d.get("leer", True)})])
        L.reihe([(1, T("Auf die Lochplatte übernehmen"), "planen:uebernehmen",
                  {"gesperrt": not d.get("uebernehmen"), "farbe": REITER_AN if d.get("uebernehmen") else None,
                   "fett": True})], h=110)
        hilfe = T("Trigger: Eckpunkte setzen (waagerecht, senkrecht oder 45°); Klick auf den Startpunkt schließt "
                  "den Umriss.") if geh else T("Trigger: Anfang, nächster Klick: Ende der Strecke – weitere Klicks "
                                               "zeichnen weiter.")
        L.text([(hilfe + " " + T("Mit „Löschen“ entfernt ein Klick die Strecke bzw. das Gehäuse unter dem Laser."),
                 TEXT_GRAU)], groesse=KLEIN)

    @staticmethod
    def ansicht(L, z):
        L.reihe([(1, T("Deckel abheben") if not z.get("deckel_ab") else T("Deckel aufsetzen"), "ansicht:deckel",
                  {"an": z.get("deckel_ab")}),
                 (1, T("Verbinder ausbauen") if not z.get("ausgebaut") else T("Verbinder einbauen"),
                  "ansicht:verbinder", {"an": z.get("ausgebaut")})])
        # Ein-/Ausblenden, je Teil getrennt (blau = sichtbar)
        L.reihe([(0.95, T("Zeigen:"), "-", {}),
                 (1, T("Deckel"), "ansicht:zeige_deckel", {"an": z.get("deckel_an", True), "groesse": 38}),
                 (1, T("Verbinder"), "ansicht:zeige_verbinder", {"an": z.get("verbinder_an", True), "groesse": 38}),
                 (1, T("Lochplatte"), "ansicht:platte", {"an": z.get("platte"), "groesse": 38})])
        profile = z.get("farbprofile") or []
        for start in range(0, len(profile), 3):
            stueck = [(1, p["text"], f"farbe:{start + i}", {"an": p["an"], "groesse": 38})
                      for i, p in enumerate(profile[start:start + 3])]
            stueck += [(1, "", "-", {})] * (3 - len(stueck))            # gleiche Knopfbreite in jeder Reihe
            L.reihe([(0.95, T("Farben:") if start == 0 else "", "-", {})] + stueck)
        L.reihe([(0.95, T("Lochplatte:"), "-", {}),
                 (1, T("Durchsichtig"), "ansicht:durchsichtig", {"an": not z.get("platte_deckend"), "groesse": 38,
                                                             "gesperrt": not z.get("platte")}),
                 (1, T("Deckend"), "ansicht:deckend", {"an": bool(z.get("platte_deckend")), "groesse": 38,
                                                       "gesperrt": not z.get("platte")})])
        L.reihe([(1, T("Wandbefestigung"), "app:kappen", {"an": z.get("kappen"),
                                                          "gesperrt": not z.get("kappen_moeglich")}),
                 (1, T("Originalgröße 1:1"), "ansicht:echt", {"an": z.get("echt")})])
        L.reihe([(1, T("Zurücksetzen"), "ansicht:reset", {}), (1, T("VR beenden"), "ansicht:beenden", {})])
        if z.get("massstab"):
            L.text([T("Maßstab {scale}").format(scale=z["massstab"])], groesse=KLEIN)
        L.trenner()
        L.text([T("Controller"), T("Greiftaste: Platte greifen, drehen, verschieben"),
                T("Beide Greiftasten: vergrößern / verkleinern"),
                T("Stick links ←→: drehen · drücken: Menü aus/ein"),
                T("Stick rechts ↑↓: Größe · drücken: 1:1"),
                T("A: Deckel · B: zurücksetzen · X: Platte · Y: Verbinder")], groesse=KLEIN, fett_erste=True)


if __name__ == "__main__":
    import os
    import tempfile
    z = dict(seite="bearbeiten", schritt=10, rueckgaengig=True,
             auswahl=dict(name="Kanal-Winkel – winkel_2sp_40h_25t_unten_rechts", lage="Spalte 3, Zeile 5½",
                          lochlage="Lochlage: Standardlage", warnungen=["überlappt mit Teil 2"]),
             neu=neu_standard(), zeichnen=dict(breite=2, raster=1, anzahl=3, zusammenfassung="3 Teile: 1 Winkel, 2 Kanäle",
                                              bett="Gerade Stücke bis 15 Felder", uebernehmen=True),
             farbprofile=[dict(name="Standard", text="Standard", an=True), dict(name="Bunt", text="Bunt", an=False),
                          dict(name="Dunkel", text="Dunkel", an=False), dict(name="Werkstatt", text="Werkstatt", an=False)],
             planen=dict(modus="gehaeuse", tiefe=40, platine="Raspberry Pi 3 / 4 / 5", drehung=90, umriss=3,
                         zusammenfassung="2 Teile: 1 × Kanal-Winkel, 1 × Gehäuse", bett="Gerade Stücke bis 15 Felder",
                         warnungen=["Gehäuse ragt über die Lochplatte."], rueckgaengig=True, uebernehmen=False),
             zeichnen_an=True, planen_an=True, platte=True, kappen_moeglich=True, massstab="1 : 1,00", meldung="")
    for s, _ in SEITEN:
        img, kn = zeichne(dict(z, seite=s), hover="app:drehen_uzs")
        p = os.path.join(tempfile.gettempdir(), f"vr_menue_{s}.png")
        img.save(p)
        print(p, img.size, len(kn), "Knöpfe")
