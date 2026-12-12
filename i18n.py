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

    # --- Anordnung auf der Lochplatte (anordnung.py) ----------------------------------------------
    "Skadis-Anordnung": "Skadis arrangement",
    "Teil einstellen …": "Set up part …",
    "Öffnet den Teil-Editor: Kanal, Abzweig oder Gehäuse genau einstellen, ansehen, als STEP exportieren\nund mit "
    "„Zur Anordnung hinzufügen“ auf die Platte setzen.":
        "Opens the part editor: set up a channel, junction or enclosure in detail, view it, export it as STEP\nand "
        "put it on the board with “Add to arrangement”.",
    "Kanal zeichnen …": "Draw channel …",
    "Öffnet ein Fenster mit der Lochplatte, auf der die Form eines Kabelkanals am Raster zusammengeklickt wird.\n"
    "Daraus werden Kanäle, Winkel, T-Stücke und Kreuzungen.":
        "Opens a window with the pegboard on which the shape of a cable channel is clicked together on the grid.\n"
        "It is turned into channels, elbows, T-pieces and crosses.",
    "Teil hinzugefügt – es wird berechnet und auf einen freien Platz gesetzt.":
        "Part added – it is being calculated and placed on a free spot.",
    "{n} Teile aus der Zeichnung übernommen.": "{n} parts taken over from the drawing.",
    "Teil-Editor": "Part editor",
    "Zur Anordnung hinzufügen": "Add to arrangement",
    "Setzt das eingestellte Teil auf einen freien Platz der Lochplatte im Hauptfenster.":
        "Puts the part set up here on a free spot of the pegboard in the main window.",
    "Zur Anordnung hinzugefügt": "Added to arrangement",
    # --- VR-Menü (vr_menue.py, vr_ansicht.py, vr_steuerung.py)
    "Bearbeiten": "Edit",
    "Neu": "New",
    "Zeichnen": "Draw",
    "Kabelkanal": "Cable channel",
    "Winkel": "Elbow",
    "T-Stück": "T-piece",
    "Kreuzung": "Cross",
    "senkrecht": "vertical",
    "waagerecht": "horizontal",
    "┬  Abzweig unten": "┬  branch down",
    "┴  Abzweig oben": "┴  branch up",
    "├  Abzweig rechts": "├  branch right",
    "┤  Abzweig links": "┤  branch left",
    "Abgang senkr.:": "Vert. branch:",
    "Abgang waagr.:": "Horiz. branch:",
    "Richtung:": "Direction:",
    "Länge:": "Length:",
    "{n} Spalten": "{n} columns",
    "Schritt:": "Step:",
    "ganz": "whole",
    "halb": "half",
    "↺ 90° links": "↺ 90° left",
    "↻ 90° rechts": "↻ 90° right",
    "Auswahl aufheben": "Deselect",
    "Auf die Platte setzen": "Put on the board",
    "Das Teil kommt auf einen freien Platz und wird ausgewählt – dann mit dem Laser an seine Stelle ziehen.":
        "The part goes to a free spot and is selected – then drag it to its place with the laser.",
    "Laser auf ein Teil richten und mit dem Trigger anklicken – gedrückt halten zum Ziehen.":
        "Point the laser at a part and click it with the trigger – hold to drag.",
    "Teile werden berechnet …": "Parts are being computed …",
    "Zeichnen: AN": "Drawing: ON",
    "Zeichnen: AUS": "Drawing: OFF",
    "Malen": "Paint",
    "Radieren": "Erase",
    "Trigger gedrückt halten und über die Platte ziehen. Das Druckbett wird im Zeichenfenster am Bildschirm "
    "eingestellt.":
        "Hold the trigger and drag across the board. The print bed is set in the drawing window on the screen.",
    "Rot markierte Teile passen so nicht – anders zeichnen.": "Parts marked red do not work like this – draw "
                                                               "differently.",
    "Deckel abheben": "Lift lid",
    "Deckel aufsetzen": "Put lid on",
    "Verbinder ausbauen": "Remove connectors",
    "Verbinder einbauen": "Insert connectors",
    "Wandbefestigung": "Wall mount",
    "Zeigen:": "Show:",
    "Deckel": "Lid",
    "Verbinder": "Connectors",
    "Originalgröße 1:1": "Real size 1:1",
    "Zurücksetzen": "Reset",
    "VR beenden": "Quit VR",
    "Controller": "Controllers",
    "Greiftaste: Platte greifen, drehen, verschieben": "Grip: grab the board, rotate, move",
    "Beide Greiftasten: vergrößern / verkleinern": "Both grips: scale up / down",
    "Stick links ←→: drehen · drücken: Menü aus/ein": "Left stick ←→: rotate · press: menu off/on",
    "Stick rechts ↑↓: Größe · drücken: 1:1": "Right stick ↑↓: size · press: 1:1",
    "A: Deckel · B: zurücksetzen · X: Platte · Y: Verbinder": "A: lid · B: reset · X: board · Y: connectors",
    "Fehler: {e}": "Error: {e}",
    "VR-Anordnung (Spiegel, linkes Auge)": "VR arrangement (mirror, left eye)",
    # --- Kanal zeichnen (kanal_zeichnen.py)
    "Kabelkanal am Skadis-Raster zeichnen": "Draw cable channel on the Skadis grid",
    # --- Kanalverlauf planen (kanal_plan.py) ---
    '<b>Bedienung</b><br>Links klicken: Anfang, nächster Klick: Ende der Strecke (nur waagerecht oder senkrecht) – weitere Klicks zeichnen weiter<br>Doppelklick, Esc oder rechts klicken: Linienzug beenden<br>Rechts auf eine Strecke klicken: Strecke löschen<br>Strg + Mausrad: zoomen<br><br>Die Linien sind die Mitte der Kanäle. Wo sie sich treffen, entstehen Winkel, T-Stücke und Kreuzungen; ihre Arme werden so lang, wie das Druckbett erlaubt, der Stoß liegt möglichst mittig.<br><br>Gestrichelte Linien: Mitte vorhandener Kanäle. Trifft eine neue Linie darauf, wird dort ein Kreuz, T-Stück oder Winkel eingefügt – auch bei anderer Breite (der Abzweig bekommt dann je Richtung die passende Breite); die vorhandenen Teile werden neu aufgeteilt.<br><br><b>Gehäuse-Umriss</b><br>Links klicken: Eckpunkte setzen (waagerecht, senkrecht oder 45°)<br>Klick auf den Startpunkt oder Doppelklick: Umriss schließen – die Fläche wird zum Gehäuse<br>Rechts klicken: letzten Punkt zurücknehmen bzw. Gehäuse unter der Maus löschen<br>Kanäle, die an einer geraden Gehäusewand enden, werden dort angeschlossen.<br><br>Grau: Teile, die schon auf der Platte liegen. Rot: Teile überlappen sich oder passen so nicht.':
        '<b>Controls</b><br>Left click: start, next click: end of the segment (horizontal or vertical only) – further clicks keep drawing<br>Double click, Esc or right click: finish the line<br>Right click on a segment: delete it<br>Ctrl + mouse wheel: zoom<br><br>The lines are the centre of the channels. Where they meet, corners, T-pieces and crossings are created; their arms get as long as the print bed allows, joints lie as close to the middle as possible.<br><br>Dashed lines: centre of existing channels. If a new line meets one, a crossing, T-piece or corner is inserted there – even with a different width (the junction then gets the matching width in each direction); the existing parts are split up anew.<br><br><b>Enclosure outline</b><br>Left click: set corners (horizontal, vertical or 45°)<br>Click on the start point or double click: close the outline – the area becomes an enclosure<br>Right click: remove the last point or delete the enclosure under the mouse<br>Channels ending at a straight enclosure wall are connected there.<br><br>Grey: parts already on the board. Red: parts overlap or do not fit like this.',
    'Gehäuse-Umriss':
        'Enclosure outline',
    'Umriss eines Gehäuses zeichnen: waagerecht, senkrecht oder 45°. Klick auf den Startpunkt oder Doppelklick schließt ihn;\ndie Fläche darin wird zu einem Gehäuse in genau dieser Form (Rückwand, Wände, Deckel).':
        'Draw the outline of an enclosure: horizontal, vertical or 45°. Clicking the start point or a double click closes it;\nthe area inside becomes an enclosure of exactly this shape (back, walls, lid).',
    'Aufbautiefe der Gehäuse ohne Deckel (inkl. Rückwand)':
        'Depth of the enclosures without lid (incl. back wall)',
    'Gehäusetiefe:':
        'Enclosure depth:',
    'Umriss lässt sich so nicht schließen: die letzte Kante muss waagerecht, senkrecht oder 45° zum Startpunkt laufen, und Kanten dürfen sich nicht kreuzen.':
        'The outline cannot be closed like this: the last edge must run horizontally, vertically or at 45° to the start point, and edges must not cross.',
    'Gehäuse-Umriss kreuzt sich selbst.':
        'The enclosure outline crosses itself.',
    'Gehäuse zu klein für einen Verbinder.':
        'Enclosure too small for a connector.',
    'Gehäuse ragt über die Lochplatte.':
        'Enclosure sticks out over the pegboard.',
    'Gehäuse passt nicht aufs Druckbett ({b} × {h} mm).':
        'Enclosure does not fit on the print bed ({b} × {h} mm).',
    'Gehäuse-Umriss braucht mindestens drei Ecken und eine Fläche.':
        'An enclosure outline needs at least three corners and an area.',
    'Gehäuse-Umriss ist an einer Stelle zu schmal.':
        'The enclosure outline is too narrow at one point.',
    'Kein Platz für einen Verbinder – Gehäuse-Umriss größer zeichnen.':
        'No room for a connector – draw the enclosure outline larger.',
    "Die Berechnung hing erneut – es wird jetzt nur noch auf einem Kern gerechnet (langsamer, aber sicher).":
        "The calculation hung again – from now on only one core is used (slower, but safe).",
    "Die Berechnung hing – die Rechenprozesse wurden neu gestartet.":
        "The calculation hung – the worker processes were restarted.",
    "{n} vorhandene Teile werden dabei neu aufgeteilt und ersetzt (gestrichelt).":
        "{n} existing parts are split up anew and replaced (dashed).",
    "Kanalverlauf planen": "Plan channel route",
    "Verlauf planen …": "Plan route …",
    "Öffnet ein Fenster, in dem der ganze Kanalverlauf als Mittellinien gezeichnet wird (nur waagerecht/senkrecht).\nBeim Übernehmen entstehen daraus mit der eingestellten Breite Kanäle, Winkel, T-Stücke und Kreuzungen;\ndie Arme werden so lang, wie das Druckbett erlaubt, der Stoß liegt möglichst mittig.":
        "Opens a window in which the whole channel route is drawn as centre lines (horizontal/vertical only).\nWhen taken over, the set width turns them into channels, corners, T-pieces and crossings;\nthe arms get as long as the print bed allows, joints lie as close to the middle as possible.",
    "Erst jetzt wird aus dem Plan mit der eingestellten Kanalbreite ein Satz Teile – sie werden an genau diese Stelle der Anordnung gesetzt.\nDer Plan wird danach geleert (Rückgängig holt ihn zurück).":
        "Only now is the plan turned into a set of parts with the set channel width – they are placed at exactly this spot of the layout.\nThe plan is cleared afterwards (Undo brings it back).",
    "Rote Punkte: Bei dieser Breite liegt der Kanal dort nicht auf ganzen Spalten/Zeilen – Raster „halbe Spalte/Zeile“ wählen oder die Linien um ein halbes Feld verschieben.":
        "Red dots: with this width the channel would not lie on whole columns/rows there – choose the grid “half column/row” or move the lines by half a field.",
    "Kanal": "Channel",
    "Breite des Kanals in Rasterfeldern (je 20 mm) – senkrecht und waagerecht gleich":
        "Width of the channel in grid cells (20 mm each) – the same vertically and horizontally",
    "Druckbett": "Print bed",
    "Drucker:": "Printer:",
    "Druckbett des 3D-Druckers: Daraus wird berechnet, wie groß ein Teil werden darf.\nLängere gerade Stücke werden "
    "in gleich lange Teile geteilt, Abgänge von Winkeln, T-Stücken und Kreuzungen entsprechend gekürzt.":
        "Print bed of the 3D printer: used to work out how large a part may be.\nLonger straight pieces are split "
        "into parts of equal length, branches of elbows, T-pieces and crosses are shortened accordingly.",
    "Teile auch schräg aufs Druckbett legen": "Parts may also lie diagonally on the print bed",
    "Lange gerade Stücke dürfen diagonal auf dem Druckbett liegen – sie können dann deutlich länger werden.":
        "Long straight pieces may lie diagonally on the print bed – they can then be considerably longer.",
    "Gerade Stücke bis {g} Felder ({mm} mm), Winkel/T-Stücke/Kreuzungen bis {a} × {a} Felder":
        "Straight pieces up to {g} cells ({mm} mm), elbows/T-pieces/crosses up to {a} × {a} cells",
    "Rückgängig": "Undo",
    "Leeren": "Clear",
    "Auf die Lochplatte übernehmen": "Put on the pegboard",
    "Setzt die Teile an genau diese Stelle der Anordnung. Die Zeichnung wird danach geleert (Rückgängig holt sie "
    "zurück).":
        "Puts the parts at exactly this spot of the arrangement. The drawing is cleared afterwards (Undo brings it "
        "back).",
    "<b>Bedienung</b><br>Links klicken / ziehen: Kanal zeichnen<br>Rechts klicken / ziehen: radieren<br>Umschalt + "
    "Klick: gerade Linie vom letzten Punkt<br>Strg + Mausrad: zoomen<br><br>Grau: Teile, die schon auf der Platte "
    "liegen. Rot: Teile überlappen sich oder sind zu kurz.":
        "<b>Controls</b><br>Left click / drag: draw channel<br>Right click / drag: erase<br>Shift + click: straight "
        "line from the last point<br>Ctrl + mouse wheel: zoom<br><br>Grey: parts already on the board. Red: parts "
        "overlap or are too short.",
    "Noch nichts gezeichnet.": "Nothing drawn yet.",
    "{n} Teile": "{n} parts",
    "Rot markierte Teile überlappen sich oder passen so nicht: gerade Stücke brauchen Platz für einen Verbinder "
    "(senkrecht etwa 3, waagerecht 2 Felder) und sind ganze Felder lang – Linien weiter auseinander, länger oder um "
    "ein halbes Feld anders zeichnen.":
        "Parts marked red overlap or do not work like this: straight pieces need room for a connector (about 3 cells "
        "vertically, 2 horizontally) and are whole cells long – draw the lines further apart, longer or shifted by "
        "half a cell.",
    "Raster:": "Grid:",
    "Zeichenraster: Der Kanal kann auch um halbe Spalten/Zeilen versetzt liegen, Abgänge von Abzweigen können halbe "
    "Felder lang sein.\nGerade Stücke bleiben ganze Felder lang.":
        "Drawing grid: the channel can also be shifted by half columns/rows, branches of junctions can be half cells "
        "long.\nStraight pieces stay whole cells long.",
    "Teil anklicken und ziehen · Pfeiltasten verschieben · Entf entfernen · Strg+D duplizieren":
        "Click and drag a part · arrow keys move · Del removes · Ctrl+D duplicates",
    "Lochplatte": "Pegboard",
    "Größe:": "Size:",
    "Breite:": "Width:",
    "IKEA Skådis 36 × 56 cm": "IKEA Skådis 36 × 56 cm",
    "IKEA Skådis 56 × 56 cm": "IKEA Skådis 56 × 56 cm",
    "IKEA Skådis 76 × 56 cm": "IKEA Skådis 76 × 56 cm",
    "eigene Größe": "custom size",
    "{b} × {h} mm, {n} Löcher": "{b} × {h} mm, {n} holes",
    "Teile": "Parts",
    "(Pfeiltasten in der Ansicht)": "(arrow keys in the view)",
    "Einrasten beim Ziehen und Schrittweite der Pfeiltasten": "Snapping while dragging and step of the arrow keys",
    "Duplizieren": "Duplicate",
    "Entfernen": "Remove",
    "Alle entfernen": "Remove all",
    "Alle Teile von der Platte entfernen?": "Remove all parts from the board?",
    "Verbinder + Verriegelung anzeigen": "Show connectors + locks",
    "Datei": "File",
    "Speichern …": "Save …",
    "Projekt speichern …": "Save project …",
    "Weiß": "White",
    "Lochplatte:": "Pegboard:",
    "Durchsichtig": "See-through",
    "Deckend": "Opaque",
    "X: Lochplatte durchsichtig / deckend / aus": "X: pegboard see-through / opaque / off",
    "Schwarz": "Black",
    "Holz": "Wood",
    "Farbe der IKEA-Platte „{n}“ einsetzen": "Use the colour of the IKEA board \"{n}\"",
    "Projekt laden …": "Open project …",
    "Nur Anordnung speichern …": "Save arrangement only …",
    "Nur Anordnung laden …": "Load arrangement only …",
    "Projekt speichern": "Save project",
    "Projekt laden": "Open project",
    "Skadis-Projekt (*.skadis)": "Skadis project (*.skadis)",
    "Projekt gespeichert: ": "Project saved: ",
    "Projekt geladen: ": "Project loaded: ",
    "Kein Skadis-Projekt": "Not a Skadis project",
    "Speichert alles: Anordnung, Plan, Zeichnung, Teil-Editor, Farbprofile und alle Einstellungen":
        "Saves everything: arrangement, plan, drawing, part editor, colour profiles and all settings",
    "Laden …": "Load …",
    "Stückliste …": "Parts list …",
    "Alle Teile als STEP …": "All parts as STEP …",
    "Anordnung als STEP …": "Arrangement as STEP …",
    "Anordnung mit Lochplatte (dauert länger)": "Arrangement with pegboard (takes longer)",
    "Teil ziehen: verschieben · sonst links ziehen: drehen · Mausrad: zoomen · Mitte/Shift+Links: verschieben der "
    "Ansicht · R: Teil drehen": "Drag a part: move · otherwise left drag: rotate · wheel: zoom · middle/Shift+left: pan the "
    "view · R: rotate part",
    "Spalte {x}, Zeile {y}": "column {x}, row {y}",
    "(gezählt von oben links)": "(counted from top left)",
    "wird berechnet …": "being calculated …",
    "Kein Teil gewählt.": "No part selected.",
    "Noch keine Teile – „Teil einstellen …“ öffnet den Teil-Editor, „Kanal zeichnen …“ das Zeichenfenster.":
        "No parts yet – “Set up part …” opens the part editor, “Draw channel …” the drawing window.",
    "Lochlage: ": "Slot position: ",
    "{n} Verbinder": "{n} connectors",
    "ragt über die Lochplatte": "sticks out over the pegboard",
    "überlappt mit Teil {n}": "overlaps with part {n}",
    "{n} Verbinder ohne Loch in der Platte": "{n} connectors without a hole in the board",
    "liegt auf einer Wandbefestigung": "sits on a wall mount",
    "Wandbefestigung in den Ecklöchern": "Wall mount in the corner holes",
    "Zeigt die runden Kappen der IKEA-Wandbefestigung, die auf vier Lochpositionen nahe den Ecken sitzen.\nTeile, "
    "die darauf liegen, werden markiert. Nur bei den IKEA-Größen.":
        "Shows the round caps of the IKEA wall mount that sit on four hole positions near the corners.\nParts lying "
        "on them are marked. Only for the IKEA sizes.",
    "Teile liegen auf einer Wandbefestigung.": "Parts sit on a wall mount.",
    "Teil kann nicht erzeugt werden": "Part cannot be generated",
    "Keine Skadis-Anordnung": "Not a Skadis arrangement",
    "Anordnung speichern": "Save arrangement",
    "Anordnung laden": "Load arrangement",
    "Skadis-Anordnung (*.json)": "Skadis arrangement (*.json)",
    "Gespeichert: ": "Saved: ",
    "Es werden noch Teile berechnet – bitte kurz warten.": "Parts are still being calculated – please wait a moment.",
    "Noch keine Teile auf der Platte.": "No parts on the board yet.",
    "Stückliste": "Parts list",
    "Anzahl": "Quantity",
    "Art": "Type",
    "Teil (Dateiname)": "Part (file name)",
    "Maße (mm)": "Dimensions (mm)",
    "Verbinder je Teil": "Connectors per part",
    "Summe: {t} Teile ({v} verschiedene), {n} Verbinder + {n} Verriegelungen":
        "Total: {t} parts ({v} different), {n} connectors + {n} locks",
    "Als CSV speichern …": "Save as CSV …",
    "Schließen": "Close",
    "Stückliste speichern": "Save parts list",
    "Exportiere Teile …": "Exporting parts …",
    "Abbrechen": "Cancel",
    "Anordnung als STEP": "Arrangement as STEP",
    "Exportiere Anordnung …": "Exporting arrangement …",
    "Lochplatte wird erzeugt …": "Generating pegboard …",
    "Speichere STEP …": "Saving STEP …",
    "{t} Teile  ·  {n} Verbinder": "{t} parts  ·  {n} connectors",

    "Standardwerte": "Defaults",
    "Tiefe 25 mm, Rückwand 2 mm, Skadis-Platte 5 mm": "Depth 25 mm, back wall 2 mm, Skadis board 5 mm",
    "↻ 90° drehen": "↻ Rotate 90°",
    "↺ 90° drehen": "↺ Rotate 90°",
    "Im Uhrzeigersinn drehen (Taste R in der Ansicht)": "Rotate clockwise (key R in the view)",
    "Gegen den Uhrzeigersinn drehen (Umschalt+R in der Ansicht)": "Rotate counter-clockwise (Shift+R in the view)",
    "Das Teil wird als gedrehte Variante neu erzeugt (senkrecht ↔ waagerecht), damit seine Langlöcher weiter auf die Platte passen.":
        "The part is regenerated as a rotated variant (vertical ↔ horizontal) so that its slots still fit the board.",
    # --- Platine / Abstandsbolzen
    "Raspberry Pi 3 / 4 / 5": "Raspberry Pi 3 / 4 / 5",
    "Raspberry Pi Zero": "Raspberry Pi Zero",
    "Arduino Uno": "Arduino Uno",
    "Arduino Mega 2560": "Arduino Mega 2560",
    "Eigene (Rechteck)": "Custom (rectangle)",
    "M3 Gewindeeinsatz (einschmelzen)": "M3 heat-set insert",
    "M2,5 Gewindeeinsatz (einschmelzen)": "M2.5 heat-set insert",
    "M3 Schraube, selbstschneidend": "M3 screw, self-tapping",
    "M2,5 Schraube, selbstschneidend": "M2.5 screw, self-tapping",
    "Platine: Lochabstand muss kleiner als die Platine sein.": "PCB: hole spacing must be smaller than the board.",
    "Unbekannte Befestigung '{b}'.": "Unknown fastening '{b}'.",
    "Abstandsbolzen zu niedrig für die Befestigung: mindestens {h} mm.":
        "Standoffs too low for the fastening: at least {h} mm.",
    "Platine mit Bauteilen zu hoch: {o} mm über der Rückseite, unter dem Deckel ist nur bis {t} mm Platz – Tiefe "
    "erhöhen oder Bolzen kürzer.":
        "PCB with components too high: {o} mm above the back, there is only room up to {t} mm below the lid – "
        "increase the depth or use shorter standoffs.",
    "Platine passt an dieser Stelle nicht ins Gehäuse (Wände, Rastzungen des Deckels).":
        "The PCB does not fit into the enclosure at this position (walls, snap tongues of the lid).",
    "Die Abstandsbolzen lassen weniger als {n} Verbinder übrig.": "The standoffs leave fewer than {n} connectors.",
    "Platine läge auf der Verriegelung eines Verbinders – Bolzen mindestens {h} mm hoch.":
        "The PCB would rest on a connector lock – standoffs at least {h} mm high.",
    "Freie Lage z. B. bei X = {x} mm, Y = {y} mm (Knopf „Freie Lage suchen“).":
        "Free position e.g. at X = {x} mm, Y = {y} mm (button \"Find free position\").",
    "Keine freie Lage gefunden – Gehäuse größer machen, Platine drehen oder Bolzen höher.":
        "No free position found – make the enclosure larger, rotate the PCB or use higher standoffs.",
    "Keine passende Lage gefunden – Gehäuse größer machen, Platine drehen oder Bolzen höher.":
        "No suitable position found – make the enclosure larger, rotate the PCB or use higher standoffs.",
    "Platine: ": "PCB: ",
    "Abstandsbolzen für Platine": "Standoffs for a PCB",
    "Nur Gehäuse: Bolzen auf der Rückwand, auf die eine Platine geschraubt wird.\nVerbinder, die einem Bolzen im Weg "
    "sind, entfallen (kein Langloch an dieser Stelle).":
        "Enclosures only: standoffs on the back wall to screw a PCB onto.\nConnectors in the way of a standoff are "
        "left out (no slot at that spot).",
    "Breite der Platine": "Width of the PCB",
    "Höhe der Platine": "Height of the PCB",
    "Lochabstand waagerecht (Mitte zu Mitte)": "Horizontal hole spacing (centre to centre)",
    "Lochabstand senkrecht (Mitte zu Mitte)": "Vertical hole spacing (centre to centre)",
    "Platine gegen den Uhrzeigersinn drehen": "Rotate the PCB counter-clockwise",
    "Lage der Platinenmitte relativ zur Gehäusemitte (+ = rechts)":
        "Position of the PCB centre relative to the enclosure centre (+ = right)",
    "Lage der Platinenmitte relativ zur Gehäusemitte (+ = oben)":
        "Position of the PCB centre relative to the enclosure centre (+ = up)",
    "Höhe der Abstandsbolzen über der Rückwand": "Height of the standoffs above the back wall",
    "Höchstes Bauteil über der Platine – wird gegen den Deckel geprüft":
        "Tallest component above the PCB – checked against the lid",
    "Freie Lage suchen": "Find free position",
    "Setzt die Platine möglichst mittig ins Gehäuse – so nah an die Mitte, wie sie\nneben Wände, Rastzungen und "
    "Verbinder passt.":
        "Places the PCB as centred in the enclosure as possible – as close to the centre as it\nfits beside walls, "
        "lid tongues and connectors.",
    "Vorlage:": "Template:",
    "Platine (B × H):": "PCB (W × H):",
    "Lochabstand (X × Y):": "Hole spacing (X × Y):",
    "Drehung:": "Rotation:",
    "Lage X / Y:": "Position X / Y:",
    "Bolzenhöhe:": "Standoff height:",
    "Befestigung:": "Fastening:",
    "Bauteilhöhe:": "Component height:",
    "Platine + Bauraum anzeigen": "Show PCB + component space",
    "Platine: {n} Abstandsbolzen, {w} Verbinder entfallen": "PCB: {n} standoffs, {w} connectors left out",
    # --- Lochrasterplatinen
    "Lochraster 80 × 20 mm": "Perfboard 80 × 20 mm",
    "Lochraster 70 × 30 mm": "Perfboard 70 × 30 mm",
    "Lochraster 60 × 40 mm": "Perfboard 60 × 40 mm",
    "Lochraster 70 × 50 mm": "Perfboard 70 × 50 mm",
    "Lochraster 80 × 60 mm": "Perfboard 80 × 60 mm",
    "Lochraster 90 × 70 mm": "Perfboard 90 × 70 mm",
    "Lochraster 120 × 80 mm": "Perfboard 120 × 80 mm",
    "Lochraster 150 × 90 mm": "Perfboard 150 × 90 mm",
    "M2 Gewindeeinsatz (einschmelzen)": "M2 heat-set insert",
    "M2 Schraube, selbstschneidend": "M2 screw, self-tapping",
    "M2 Schraube + Sechskantmutter (Rückseite)": "M2 screw + hex nut (back side)",
    "Keine Platine": "No circuit board",
    "Gewähltes Teil als STEP …": "Selected part as STEP …",
    "Gewähltes Teil als STEP": "Selected part as STEP",
    "Das angeklickte Teil als STEP speichern: Unterteil und Deckel (Deckel in Drucklage)":
        "Save the clicked part as STEP: base and lid (lid in print orientation)",
    "Erst ein Teil anklicken (in der Ansicht oder in der Teileliste).":
        "Click a part first (in the view or in the parts list).",
    "Das Teil wird noch berechnet – bitte kurz warten.": "The part is still being computed – please wait a moment.",
    "Dieses Teil lässt sich so nicht erzeugen:": "This part cannot be generated like this:",
    "Rückwand auf {m} mm angehoben – Platz für die Muttern in der Rückseite.":
        "Back wall raised to {m} mm – room for the nuts in the back.",
    "Bohrung in den Bolzen: Gewindeeinsatz zum Einschmelzen (mit dem Lötkolben), Kernloch für eine selbstschneidende Schraube oder Durchgangsloch mit Sechskantmutter, die von der Rückseite eingelassen wird (Rückwand wird dafür dicker)":
        "Hole in the standoffs: heat-set insert (melted in with a soldering iron), pilot hole for a self-tapping screw or through hole with a hex nut recessed from the back (the back wall gets thicker for it)",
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
    # Plattenverbund
    "Platten:": "Boards:",
    "Platte:": "Board:",
    "Anhängen:": "Attach:",
    "Platte wählen – Größe, Verschieben und Entfernen gelten für sie.":
        "Select a board – size, moving and removing apply to it.",
    "Gleich große Platte {s} an die gewählte anhängen (rastet Kante an Kante ein)":
        "Attach a board of the same size {s} of the selected one (snaps edge to edge)",
    "Gewählte Platte um 2 Felder (40 mm) verschieben – Teile darauf wandern mit":
        "Move the selected board by 2 cells (40 mm) – parts on it move along",
    "Gewählte Platte entfernen (die Teile bleiben liegen)": "Remove the selected board (parts stay where they are)",
    "Dort liegt schon eine Platte.": "There already is a board there.",
    "Platte angehängt.": "Board attached.",
    "Platten überlappen": "Boards overlap",
    "Zusammen: {n} Platten, {b} × {h} mm, {l} Löcher": "Together: {n} boards, {b} × {h} mm, {l} holes",
    "{sp} × {ze} Felder": "{sp} × {ze} cells",
    # Ein-/Ausblenden über der 3D-Ansicht
    "Anzeigen:": "Show:",
    "Ein-/ausblenden (blau = sichtbar)": "Show / hide (blue = visible)",
    "Platine + Bauraum": "Board + clearance",
    # Farbprofile (farben.py)
    "Farben": "Colours",
    "Farben:": "Colours:",
    "Farbprofile": "Colour profiles",
    "Farbprofile bearbeiten …": "Edit colour profiles …",
    "Profil:": "Profile:",
    "Standard": "Default",
    "Speichern": "Save",
    "Speichern unter": "Save as",
    "Speichern unter …": "Save as …",
    "Löschen": "Delete",
    "Importieren …": "Import …",
    "Exportieren …": "Export …",
    "Standardfarben einsetzen": "Use default colours",
    "Übernehmen": "Apply",
    "Skådis-Lochplatte": "Skådis pegboard",
    "Verriegelung": "Lock",
    "Platine (Vorschau)": "Circuit board (preview)",
    "Hintergrund unten": "Background bottom",
    "Gehäusedeckel": "Enclosure lid",
    "Platine im Gehäuse": "Circuit board in the enclosure",
    # VR: Seite „Planen“ (vr_menue.py)
    "Planen": "Plan",
    "Planen: AN": "Planning: ON",
    "Planen: AUS": "Planning: OFF",
    "Setzen": "Place",
    "Platine:": "Board:",
    "keine": "none",
    "Punkt zurück": "Undo point",
    "Umriss schließen": "Close outline",
    "Linie beenden": "End line",
    "Trigger: Eckpunkte setzen (waagerecht, senkrecht oder 45°); Klick auf den Startpunkt schließt den Umriss.":
        "Trigger: place corners (horizontal, vertical or 45°); clicking the start point closes the outline.",
    "Trigger: Anfang, nächster Klick: Ende der Strecke – weitere Klicks zeichnen weiter.":
        "Trigger: start, next click: end of the segment – further clicks keep drawing.",
    "Mit „Löschen“ entfernt ein Klick die Strecke bzw. das Gehäuse unter dem Laser.":
        "With “Delete”, a click removes the segment or enclosure under the laser.",
    "Abstandsbolzen auf der Rückwand der gezeichneten Gehäuse, auf die eine Platine geschraubt wird.\nDie Lage "
    "sucht das Programm selbst: möglichst mittig, ohne Wände und Rastzungen.\n„Keine Platine“ = Gehäuse ohne "
    "Bolzen. Gilt für alle Gehäuse dieses Plans.":
        "Standoffs on the back wall of the drawn enclosures for screwing on a circuit board.\nThe program finds the "
        "position itself: as central as possible, clear of walls and snap tongues.\n“No circuit board” = "
        "enclosures without standoffs. Applies to all enclosures in this plan.",
    "Hintergrund oben": "Background top",
    "Name des Profils:": "Profile name:",
    "Profil „{n}“ löschen?": "Delete profile “{n}”?",
    "Profil „{n}“ überschreiben?": "Overwrite profile “{n}”?",
    "Geänderte Farben verwerfen?": "Discard the changed colours?",
    "Änderungen noch nicht gespeichert.": "Changes not saved yet.",
    "„Standard“ kann nicht überschrieben werden.": "“Default” cannot be overwritten.",
    "„Standard“ lässt sich nicht ändern – geänderte Farben mit „Speichern unter …“ als eigenes Profil sichern.":
        "“Default” cannot be changed – use “Save as …” to keep changed colours as your own profile.",
    "Farbprofil importieren": "Import colour profile",
    "Farbprofil exportieren": "Export colour profile",
    "Farbprofil (*.json)": "Colour profile (*.json)",
    "Die Datei ist kein Farbprofil des Skadis-Generators.": "The file is not a Skadis generator colour profile.",
}
