"""
Sprachumschaltung (Deutsch / Englisch) für Oberfläche, Fehlermeldungen und VR-Ansicht.

Deutsch ist die Ausgangssprache: T("deutscher Text") liefert bei Englisch die Übersetzung aus EN,
sonst den Text selbst. Platzhalter werden danach mit .format() gefüllt.
"""

LANG = "de"


def system_language():
    """'de' bei deutscher Windows-Oberfläche, sonst 'en'."""
    try:
        import ctypes
        return "de" if (ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF) == 0x07 else "en"
    except Exception:  # noqa: BLE001
        import locale
        return "de" if (locale.getlocale()[0] or "").lower().startswith(("de", "german")) else "en"


def set_language(code):
    """code: 'auto' | 'de' | 'en'"""
    global LANG
    LANG = system_language() if code in (None, "", "auto") else code


def T(text):
    if LANG == "de":
        return text
    return EN.get(text, text)


def zahl(text):
    """Dezimalkomma im Deutschen."""
    return text.replace(".", ",") if LANG == "de" else text


EN = {
    # --- Bauteile / Richtungen / Wände --------------------------------------------------------
    "Kabelkanal (gerade)": "Cable channel (straight)",
    "Kanal-Winkel": "Channel elbow",
    "Kanal-T-Stück": "Channel T-piece",
    "Kanal-Kreuzung": "Channel cross",
    "Gehäuse": "Enclosure",
    "vertikal (Kabel laufen senkrecht)": "vertical (cables run vertically)",
    "horizontal (Kabel laufen waagerecht)": "horizontal (cables run horizontally)",
    "┌  unten + rechts": "┌  bottom + right",
    "┐  unten + links": "┐  bottom + left",
    "└  oben + rechts": "└  top + right",
    "┘  oben + links": "┘  top + left",
    "┬  nach unten": "┬  down",
    "┴  nach oben": "┴  up",
    "├  nach rechts": "├  right",
    "┤  nach links": "┤  left",
    "┼  alle vier Seiten offen": "┼  all four sides open",
    "unten": "bottom",
    "oben": "top",
    "links": "left",
    "rechts": "right",
    "Zeilen": "rows",
    "Spalten": "columns",

    # --- Hauptfenster: Parameter ------------------------------------------------------------
    "Skadis Kabelkanal & Gehäuse – Generator": "Skadis Cable Channel & Enclosure – Generator",
    "Bereit": "Ready",
    "Bauteil": "Part",
    "Art:": "Type:",
    "Kabelrichtung:": "Cable direction:",
    "Offene Seiten:": "Open sides:",
    "Abzweig:": "Branch:",
    "Abgänge:": "Branches:",
    "Spalten (je 20 mm):": "Columns (20 mm each):",
    "Breite senkr. Abgang (Spalten):": "Width vert. branch (columns):",
    "Höhe:": "Height:",
    "Breite waagr. Abgang:": "Width horiz. branch:",
    "Länge senkr. Abgänge:": "Length vert. branches:",
    "Länge waagr. Abgänge:": "Length horiz. branches:",
    "Tiefe:": "Depth:",
    "Rückwand:": "Back wall:",
    "Skadis-Platte:": "Skadis board:",
    "Lüftungsschlitze im Deckel": "Ventilation slots in the lid",
    "Lage auf der Platte:": "Position on board:",
    "Standardlage": "default position",
    "Angeschnittene Langlöcher an offenen Enden": "Partial slots at open ends",
    "Auch Langlöcher an offenen Enden/Ausgängen, die nicht vollständig ins Teil passen.\nZwei aneinandergesetzte "
    "Teile ergänzen sich dort zu einem ganzen Langloch.\nHier sitzt kein Verbinder; sie werden mit exportiert.":
        "Also slots at open ends/outlets that do not fit completely into the part.\nTwo parts placed next to "
        "each other complete them to a whole slot.\nNo connector sits there; they are included in the export.",
    "verschoben: ": "shifted: ",
    "Spalte": "column",
    "Zeile": "row",
    "nach links": "to the left",
    "nach rechts": "to the right",
    "nach oben": "up",
    "nach unten": "down",
    "ganze Spalte/Zeile": "whole column/row",
    "halbe Spalte/Zeile": "half column/row",
    "Schrittweite der Pfeilknöpfe": "Step size of the arrow buttons",
    "Verschiebung zurücksetzen": "Reset shift",
    "Teil auf der Lochplatte verschieben (ganze oder halbe Spalten/Zeilen) – die Langlöcher wandern im\n"
    "Teil entsprechend mit. Im Skadis-Raster sind Nachbarspalten um eine Zeile versetzt: eine ganze\n"
    "Spalte ergibt dasselbe Teil wie eine ganze Zeile.":
        "Move the part on the pegboard (whole or half columns/rows) – the slots in the part move\n"
        "accordingly. In the Skadis grid neighbouring columns are offset by one row: a whole column\n"
        "gives the same part as a whole row.",
    "Maße im Skadis-Raster (Zeilen / Spalten à 20 mm)": "Dimensions in Skadis grid (rows / columns of 20 mm)",
    "Höhe und Länge der Abgänge in Zeilen bzw. Spalten statt in mm.\nTiefe, Rückwand und Kabelöffnungen bleiben in mm.":
        "Height and branch lengths in rows / columns instead of mm.\nDepth, back wall and cable openings stay in mm.",
    "Höhe an der Wand. Vielfache von 20 mm lassen sich lückenlos stapeln.":
        "Height on the wall. Multiples of 20 mm can be stacked without gaps.",
    "Aufbautiefe ohne Deckel (inkl. Rückwand)": "Depth without lid (incl. back wall)",
    "Stärke der Rückwand. An den Verbindern wird sie per runder Mulde auf die Klemmdicke des Verbinders gedünnt (Platz zum Drehen).":
        "Back wall thickness. At the connectors it is thinned to the connector's clamping thickness by a round "
        "recess (room to turn).",
    "Dicke der Skadis-Lochplatte. Klemmdicke = Steg 6,8 mm − Platte − 0,1 mm":
        "Thickness of the Skadis pegboard. Clamping thickness = shaft 6.8 mm − board − 0.1 mm",
    "Länge der senkrechten Abgänge (nach oben/unten), gemessen ab Ober-/Unterkante des waagerechten Abgangs.\n"
    "Vielfache von 20 mm: der nächste Kanal schließt im Skadis-Raster an.":
        "Length of the vertical branches (up/down), measured from the top/bottom edge of the horizontal branch.\n"
        "Multiples of 20 mm: the next channel joins on the Skadis grid.",
    "Länge der waagerechten Abgänge (nach links/rechts), gemessen ab der Rasterkante des senkrechten Abgangs "
    "(ohne Seitenwand-Zugabe).\nVielfache von 20 mm: der nächste Kanal schließt im Skadis-Raster an.":
        "Length of the horizontal branches (left/right), measured from the grid edge of the vertical branch "
        "(without side-wall allowance).\nMultiples of 20 mm: the next channel joins on the Skadis grid.",
    "Breite des waagerechten Abgangs (= Höhe des waagerechten Kanals)":
        "Width of the horizontal branch (= height of the horizontal channel)",
    "Stärke der Rückwand (min. {klemm} mm = Klemmdicke des Verbinders). An den Verbindern wird sie per runder Mulde auf die Klemmdicke gedünnt.":
        "Back wall thickness (min. {klemm} mm = clamping thickness of the connector). At the connectors it is "
        "thinned to the clamping thickness by a round recess.",
    "Senkr. Abgang: {bv} mm breit (wie senkr. Kanal)<br>Gesamt: {B} × {H} mm<br>":
        "Vert. branch: {bv} mm wide (like vert. channel)<br>Overall: {B} × {H} mm<br>",
    "<i>Längen in Vielfachen von 20 mm → Anschluss im Raster</i>":
        "<i>Lengths in multiples of 20 mm → joins on the grid</i>",
    "Breite: {B} mm, Höhe: {H} mm": "Width: {B} mm, height: {H} mm",

    # --- Kabelöffnungen -----------------------------------------------------------------------
    "Kabelöffnungen": "Cable openings",
    "Wand": "Wall",
    "Breite": "Width",
    "Höhe": "Height",
    "Position": "Position",
    "Mitte": "Center",
    "+ Öffnung": "+ Opening",
    "– entfernen": "– Remove",
    "Öffnung in der Wand, direkt an der Rückwand (Lochplatten-Seite).\n"
    "Position = Mitte der Öffnung entlang der Wand, gemessen von links bzw. unten.":
        "Opening in the wall, right at the back wall (pegboard side).\n"
        "Position = center of the opening along the wall, measured from the left or bottom.",

    # --- Ansicht ------------------------------------------------------------------------------
    "Ansicht": "View",
    "Deckel anzeigen": "Show lid",
    "Skadis-Lochplatte anzeigen": "Show Skadis pegboard",
    "Verbinder anzeigen": "Show connectors",
    "Abdeckung anzeigen": "Show covers",
    "Deckel abheben:": "Lift lid:",
    "Verbinder herausziehen:": "Pull out connectors:",
    "Abdeckung abheben:": "Lift covers:",
    "Erstes Viertel: Verbinder um 90° drehen (entriegeln),\ndanach nach vorn herausziehen (bis 80 mm)":
        "First quarter: turn the connectors by 90° (unlock),\nthen pull them out to the front (up to 80 mm)",
    "Abdeckung aus der Einbaulage nach vorn abheben (mm)": "Lift the covers from the mounted position to the front (mm)",
    "In VR-Brille ansehen": "View in VR headset",
    "VR-Ansicht beenden": "Close VR view",
    "Aktuelle Vorschau in der VR-Brille zeigen (OpenXR: Virtual Desktop oder SteamVR).\n"
    "Übernimmt den momentanen Stand; nach Änderungen erneut starten.":
        "Show the current preview in the VR headset (OpenXR: Virtual Desktop or SteamVR).\n"
        "Takes the current state; start again after changes.",
    "Iso": "Iso",
    "Vorne (Wandansicht)": "Front (wall view)",
    "Rückseite": "Back",
    "Seite": "Side",
    "Oben": "Top",
    "Einpassen": "Fit",
    "Links ziehen: drehen · Mausrad: zoomen · Mitte/Shift+Links: verschieben":
        "Left drag: rotate · Wheel: zoom · Middle/Shift+Left: pan",
    "berechne …": "computing …",
    "Parameterfehler – Vorschau zeigt den letzten gültigen Stand":
        "Parameter error – preview shows the last valid state",

    # --- Export -------------------------------------------------------------------------------
    "Export (STEP)": "Export (STEP)",
    "automatisch": "automatic",
    "Name:": "Name:",
    "Ordner:": "Folder:",
    "Ausgabeordner": "Output folder",
    "zusätzlich Baugruppe (Einbaulage, mit Verbindern)": "also assembly (mounted position, with connectors)",
    "Eine STEP-Datei mit Unterteil, Deckel und Verbindern in Einbaulage – zum Prüfen in Fusion & Co.":
        "One STEP file with base, lid and connectors in mounted position – for checking in Fusion & co.",
    "zusätzlich 1 Verbinder + 1 Verriegelung (Drucklage)": "also 1 connector + 1 lock (print orientation)",
    "verbinder.step und verriegelung.step – je ein Stück, Anzahl im Slicer einstellen":
        "verbinder.step and verriegelung.step – one of each, set the quantity in the slicer",
    "STEP-Dateien exportieren": "Export STEP files",
    "Fehler": "Error",
    "Export fehlgeschlagen": "Export failed",
    "Exportiert: ": "Exported: ",
    "Export fertig": "Export finished",
    "Gespeichert:\n": "Saved:\n",
    "Ordner öffnen": "Open folder",

    # --- Info / Status ------------------------------------------------------------------------
    "Außenmaß: {B} × {H} × {T} mm (+ {D} mm Deckel)": "Outer size: {B} × {H} × {T} mm (+ {D} mm lid)",
    "Langlöcher / Verbinder: {n}": "Slots / connectors: {n}",
    "Klemmdicke an Verbindern: {k} mm": "Clamping thickness at connectors: {k} mm",
    "Innenraum frei bis Rastzunge: {f} mm": "Free interior up to snap tongue: {f} mm",
    "Vorschau aktualisiert": "Preview updated",
    "Fehler in den Parametern": "Error in the parameters",
    "Geometrie konnte nicht erzeugt werden:\n": "Geometry could not be created:\n",

    # --- VR (Oberfläche) ----------------------------------------------------------------------
    "VR-Ansicht": "VR view",
    "Noch keine Vorschau berechnet.": "No preview computed yet.",
    "{B} × {H} × {T} mm  ·  {n} Verbinder": "{B} × {H} × {T} mm  ·  {n} connectors",
    "VR-Ansicht startet … (Brille aufsetzen)": "VR view starting … (put on the headset)",
    "VR-Ansicht läuft ({rt}) – Menütaste links oder Spiegelfenster schließen zum Beenden":
        "VR view running ({rt}) – left menu button or close the mirror window to quit",
    "VR-Ansicht: ": "VR view: ",
    "VR-Ansicht beendet": "VR view closed",

    # --- Sprache ------------------------------------------------------------------------------
    "Sprache / Language": "Language / Sprache",
    "Automatisch (Windows-Sprache)": "Automatic (Windows language)",
    "Die Sprache wird nach einem Neustart übernommen. Jetzt neu starten?":
        "The language takes effect after a restart. Restart now?",

    # --- Fehlermeldungen (skadis.py) ----------------------------------------------------------
    "Richtung '{r}' passt nicht zu '{art}' ({moegl}).": "Direction '{r}' does not fit '{art}' ({moegl}).",
    "Höhe zu klein für einen waagerechten Kanal – mindestens {h} mm.":
        "Height too small for a horizontal channel – at least {h} mm.",
    "Unbekannte Art '{art}'.": "Unknown type '{art}'.",
    "Skadis-Platte {p} mm zu dick für den Verbinder (Steg {s} mm).":
        "Skadis board {p} mm too thick for the connector (shaft {s} mm).",
    "Rückwand muss mindestens {k} mm dick sein (Klemmdicke des Verbinders).":
        "Back wall must be at least {k} mm thick (clamping thickness of the connector).",
    "Tiefe zu klein: mindestens {t} mm (Rückwand/Verbinder + Klickmechanik).":
        "Depth too small: at least {t} mm (back wall/connector + snap mechanism).",
    "Kabelöffnung '{spec}': Wand '{wand}' gibt es bei diesem Teil nicht ({waende}).":
        "Cable opening '{spec}': this part has no wall '{wand}' ({waende}).",
    "Kabelöffnung '{spec}': zu hoch, max. {h} mm bei dieser Tiefe.":
        "Cable opening '{spec}': too high, max. {h} mm at this depth.",
    "Kabelöffnung '{spec}': breiter als die Wand ({b} mm innen).":
        "Cable opening '{spec}': wider than the wall ({b} mm inside).",
    "Kabelöffnung '{spec}': breiter als die Wand ({b} mm).": "Cable opening '{spec}': wider than the wall ({b} mm).",
    "Kabelöffnung '{spec}': keine Wand '{wand}' bei diesem Teil.": "Cable opening '{spec}': no wall '{wand}' on this part.",
    "Kein Platz für einen Verbinder – Höhe mindestens {h} mm (Langloch + Drehraum für den Verbinder-Flansch).":
        "No room for a connector – height at least {h} mm (slot + turning room for the connector flange).",
    "Länge der Abgänge darf nicht negativ sein.": "Branch length must not be negative.",
    "Breite des waagerechten Abgangs (Höhe) zu klein.": "Width of the horizontal branch (height) too small.",
    "Kein Platz für einen Verbinder – Spalten, Höhe oder Länge der Abgänge vergrößern.":
        "No room for a connector – increase columns, height or branch length.",
    "In dieser Lage auf der Platte ist kein Verbinder möglich – Verschiebung ändern oder Höhe bzw. Spalten vergrößern.":
        "No room for a connector in this position on the board – change the shift or increase height or columns.",

    # --- VR-Ansicht (vr_ansicht.py) -----------------------------------------------------------
    "VR-Ansicht (Spiegel, linkes Auge) – {name}": "VR view (mirror, left eye) – {name}",
    "Maßstab {scale}": "Scale {scale}",
    "Greiftaste: greifen – drehen und verschieben": "Grip: grab – rotate and move",
    "Beide Greiftasten: zusätzlich vergrößern / verkleinern": "Both grips: also scale up / down",
    "Stick rechts ↑↓: Größe   ·   drücken: Originalgröße 1:1": "Right stick ↑↓: size   ·   press: real size 1:1",
    "Stick links ←→: drehen   ·   drücken: Hilfe aus": "Left stick ←→: rotate   ·   press: hide help",
    "A: Deckel ab / auf   ·   B: zurücksetzen": "A: lid off / on   ·   B: reset",
    "X: Lochplatte ein / aus": "X: pegboard on / off",
    "Y: Verbinder + Abdeckung aus- / einbauen": "Y: remove / insert connectors + covers",
    "Menütaste: beenden": "Menu button: quit",
    "VR-Ansicht braucht das Paket pyopenxr: .venv\\Scripts\\python -m pip install pyopenxr ({e})":
        "The VR view needs the package pyopenxr: .venv\\Scripts\\python -m pip install pyopenxr ({e})",
    "VR-Ansicht fehlgeschlagen: {e}": "VR view failed: {e}",
    "Keine VR-Brille gefunden (probiert: {rt}) – Brille verbinden: Virtual Desktop oder SteamVR starten":
        "No VR headset found (tried: {rt}) – connect the headset: start Virtual Desktop or SteamVR",
}
