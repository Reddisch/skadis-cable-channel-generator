# Skadis Kabelkanäle & Gehäuse – STEP-Generator

[English](README.md) | **Deutsch**

> [!NOTE]
> **Mit KI erstellt:** Dieses Projekt wurde mit Hilfe von KI entwickelt (Claude von Anthropic, über
> Claude Code) – Code, Tests und Dokumentation.

> [!TIP]
> **Testdruck:** Ein senkrechter Kanal (2 Spalten, 100 mm) mit Deckel sowie Verbinder und Verriegelung
> sind gedruckt und passen (Deckelrastung, Verbinder-Klemmung, Langlöcher). Winkel, T-Stück, Kreuzung und
> Gehäuse nutzen dieselben Maße, sind aber selbst noch nicht gedruckt. Feinmaße stehen oben in `skadis.py`.

Parametrischer Generator für **Kabelkanäle, Winkel, T-Stücke, Kreuzungen und Gehäuse** mit Klick-Deckel
für die IKEA-SKÅDIS-Lochplatte. Ausgabe als **STEP** (Unterteil und Deckel, schon in Drucklage), dazu eine
3D-Vorschau mit Lochplatte und Verbindern und eine optionale **VR-Ansicht**.

![Oberfläche](docs/gui_de.png)

- Kanäle senkrecht oder waagerecht, Gehäuse mit Kabelöffnungen und Lüftungsschlitzen
- Gehäuse wahlweise mit Abstandsbolzen für eine Platine (Raspberry Pi, Arduino oder eigenes Lochbild)
- Winkel, T-Stück und Kreuzung mit einstellbarer Breite und Länge der Abgänge
- Maße wahlweise im Skadis-Raster (Zeilen / Spalten à 20 mm) oder in mm
- Deckel mit federnden Rastzungen (Fase an der Wurzel gegen Bruch)
- Befestigung mit Drehverbinder und Verriegelung, beide ebenfalls als STEP exportierbar
- Teile auf einer Skadis-Lochplatte anordnen (Größe wählbar), mit Stückliste und STEP-Export
- Kabelkanal-Verlauf am Skadis-Raster zusammenklicken – daraus werden automatisch Kanäle, Winkel,
  T-Stücke und Kreuzungen
- **Verlauf planen:** den ganzen Kanalverlauf als Mittellinien zeichnen; das Programm wählt Winkel,
  T-Stücke und Kreuzungen, macht die Arme so lang, wie das Druckbett erlaubt, und fügt Abzweige auch in
  schon liegende Kanäle ein
- **Gehäuse in freier Form:** Umriss mit waagerechten, senkrechten und 45°-Kanten zeichnen, auf Wunsch mit
  Platine – auch in VR
- Teile werden parallel auf mehreren Prozessorkernen berechnet; eine animierte Sanduhr zeigt, dass gerechnet
  wird (in VR als 3D-Sanduhr)
- Oberfläche auf Deutsch und Englisch (Menü „Sprache / Language“)
- Farbprofile: eigene Farbe je Bauteil, Profile speichern, laden und als Datei weitergeben (Menü „Farben“)

Nicht mit IKEA verbunden. SKÅDIS ist eine Marke von Inter IKEA Systems B.V.

## Installation (Windows)

1. [Python 3.12](https://www.python.org/downloads/) installieren (getestet mit 3.12).
2. `install.bat` ausführen – legt `.venv` an und installiert die Pakete aus `requirements.txt`
   (CadQuery, PySide6, pyopenxr …, einige hundert MB).
3. Start mit `Skadis_Generator.bat`.

## Fenster

- **Anordnung** (Hauptfenster, öffnet sich beim Start): die Lochplatte mit allen Teilen, siehe unten.
- **Teil-Editor** (Knopf „Teil einstellen …“): ein einzelnes Teil genau einstellen, ansehen und als STEP
  exportieren; **„Zur Anordnung hinzufügen“** setzt es auf die Platte.
- **Kanal zeichnen** (Knopf „Kanal zeichnen …“): Kanalverlauf am Raster zusammenklicken, siehe unten.
- **Verlauf planen** (Knopf „Verlauf planen …“): Kanäle als Mittellinien und Gehäuse-Umrisse zeichnen,
  siehe unten.

Schließen des Hauptfensters beendet das Programm.

## Teil-Editor

Links Parameter eingeben – die 3D-Vorschau rechts aktualisiert sich automatisch.
Maus: links ziehen = drehen, Mausrad = zoomen, Mitte bzw. Shift+links = verschieben.
Die zuletzt benutzten Werte werden beim Schließen gemerkt.

- **Maße im Skadis-Raster** (Standard): Höhe und Länge der Abgänge in Zeilen bzw. Spalten à 20 mm statt
  in mm. Tiefe, Rückwand und Kabelöffnungen bleiben in mm. Beim Umschalten werden die Werte umgerechnet.
- **Ansicht:** Deckel, Verbinder, Verriegelung, Lochplatte und Platine einzeln ein-/ausblenden – mit den
  Knöpfen „Anzeigen:“ direkt über der 3D-Ansicht (blau = sichtbar). Schieberegler heben
  Deckel und Abdeckung ab; der Verbinder-Regler dreht die Verbinder im ersten Viertel um 90° (entriegeln)
  und zieht sie danach heraus.
- **Export:** `*_unterteil.step` und `*_deckel.step`, wahlweise zusätzlich eine Baugruppe in Einbaulage
  und je ein Verbinder + eine Verriegelung.

- **Lage auf der Platte:** Teil um ganze oder halbe Spalten/Zeilen verschieben – die Langlöcher wandern
  im Teil mit. Eine ganze Spalte ergibt dasselbe Teil wie eine ganze Zeile (Nachbarspalten sind um eine
  Zeile versetzt).
- **Angeschnittene Langlöcher an offenen Enden:** zusätzlich unvollständige Langlöcher an Ausgängen, die
  sich mit dem Nachbarteil zu einem ganzen Langloch ergänzen (ohne Verbinder).
- **Abstandsbolzen für Platine** (nur Gehäuse): Bolzen auf der Rückwand für eine Platine – Vorlage
  **„Keine Platine“** (Gehäuse ohne Bolzen, Standard) oder die Vorlagen
  Raspberry Pi 3/4/5, Raspberry Pi Zero, Arduino Uno, Arduino Mega 2560, Lochrasterplatinen in den
  Standardgrößen 80 × 20 bis 150 × 90 mm (Löcher Ø 2 mm, 2 mm vom Rand; bei 90 × 70 Löcher Ø 3,2 mm, Lochabstand 85 × 65 mm, M3; bei 70 × 50 Lochabstand 68 × 46 mm, bei 70 × 30 65 × 25 mm, bei 60 × 40 55 × 35 mm) oder ein eigenes Rechteck
  (Platinengröße und Lochabstand). Einstellbar sind Drehung, Lage (Mitte relativ zur Gehäusemitte),
  Bolzenhöhe, Befestigung (M3/M2,5/M2 Gewindeeinsatz zum Einschmelzen, Kernloch für selbstschneidende
  Schrauben oder M2-Schraube mit Sechskantmutter) und die Höhe der Bauteile. Bei der Mutter geht die Bohrung
  durch Bolzen und Rückwand, die Mutter sitzt in einer Sechskanttasche in der Rückseite (SW 4,3 × 1,9 mm);
  die Rückwand wird dafür automatisch mindestens 3,1 mm dick. Verbinder, die einem Bolzen im Weg sind, entfallen (dort kein
  Langloch); mindestens zwei müssen bleiben. **Freie Lage suchen** setzt die Platine möglichst mittig ins
  Gehäuse – so nah an die Mitte, wie sie passt. Geprüft wird, ob Platine und Bauteile neben die Wände und unter den
  Deckel passen und ob die Platine hoch genug über den Verriegelungen liegt.

## Anordnung auf der Lochplatte

![Anordnung auf der Lochplatte](docs/anordnung_de.png)

Das Hauptfenster zeigt eine Lochplatte: IKEA 36 × 56, 56 × 56 oder 76 × 56 cm oder eine eigene Größe in
Spalten/Zeilen. Die IKEA-Platten haben 17 × 27 (36 × 56 cm), 27 × 27 (56 × 56 cm) bzw. 37 × 27 (76 × 56 cm)
Lochreihen, alle vier Ecken ohne Loch und 20 mm Rand bis zur ersten Lochmitte. „Wandbefestigung in den
Ecklöchern“ blendet die runden Kappen der IKEA-Befestigung ein (vier Lochpositionen nahe den Ecken); Teile, die
darauf liegen, werden markiert.

**Mehrere Platten:** Mit **„+ links / + rechts / + oben / + unten“** wird eine gleich große Platte an die
gewählte angehängt; sie rastet Kante an Kante ein. Zwei IKEA-Platten nebeneinander ergeben ein durchgehendes
Lochraster: An der Fuge fehlt genau eine Lochspalte bzw. -zeile, das Schachbrettmuster läuft weiter – Teile
können über die Fuge reichen. Langlöcher eines Teils, die genau auf der Stoßkante liegen, bekommen keinen
Verbinder und keine Verriegelung (Anzeige, VR, STEP, Stückliste) – die Lage ist trotzdem gültig. In der Liste „Platten“ wählt man eine Platte aus: Größe ändern, mit ← → ↑ ↓ um 2 Felder (40 mm,
Lochmuster bleibt gleich) verschieben – Teile darauf wandern mit – oder entfernen. Speichern/Laden, Zeichenfenster,
VR und STEP-Export (eine Lochplatte je Platte) berücksichtigen alle Platten.

- **Kanal an Gehäuse:** Stößt das offene Ende eines Kanals, Winkels, T-Stücks oder einer Kreuzung an eine
  Gehäusewand (bündig oder bis 2,5 mm hinein), wird das Gehäuse dort automatisch ausgeschnitten: eine Tasche
  in der Außenform des Kanals (mit Deckel, 0,3 mm Spiel) und ein Durchgang in Breite des Kabelraums (unterhalb
  der Deckelzungen). Das gilt für beliebig viele Kanäle von allen Seiten; die Stelle zählt nicht als
  Überschneidung. Solche Gehäuse bekommen im Dateinamen den Zusatz `_anschl…`.

  ![Gehäuse mit Kanälen von drei Seiten (Deckel ausgeblendet)](docs/anschluss.png)

- **Anzeigen:** Knöpfe über der 3D-Ansicht blenden Deckel, Verbinder, Verriegelung und Lochplatte einzeln
  ein/aus (blau = sichtbar).
- Teile kommen aus dem **Teil-Editor** („Zur Anordnung hinzufügen“ setzt das Teil auf einen freien Platz)
  oder aus dem Fenster **Kanal zeichnen** (an genau die gezeichnete Stelle).
- **Teil anklicken und ziehen** (sonst dreht linkes Ziehen die Ansicht), **Pfeiltasten** verschieben,
  **Entf** entfernt, **Strg+D** dupliziert. Eingerastet wird in ganzen oder halben Spalten/Zeilen.
- **↻/↺ 90° drehen** (Taste **R** / **Umschalt+R**): Das Teil wird als gedrehte Variante neu erzeugt, weil die
  Langlöcher der Platte immer senkrecht stehen – ein senkrechter Kanal wird waagerecht, Abgänge von Winkel und
  T-Stück drehen mit. Breite in Spalten und Länge tauschen; Längen, die kein Vielfaches von 20 mm sind, werden
  auf ganze Spalten gerundet.
- An jeder Stelle bekommt das Teil **automatisch die passende Lochlage**, damit seine Langlöcher auf Löcher
  der Platte treffen. Die Stückliste nennt dafür eigene Dateinamen (`…_versatz…`).
- Rot markiert: Überlappung mit einem anderen Teil, Überstand über die Platte, Verbinder ohne Plattenloch.
- **Projekt speichern / laden** (Menü „Datei“, Strg+S / Strg+O) als `.skadis`-Datei: alles in einer Datei –
  Anordnung, Plattenverbund, geplanter Verlauf, Zeichnung, Teil-Editor, Farbprofile und alle Einstellungen
  (ohne Sprache und Ordner). Beim Laden kommen die Farbprofile der Datei zu den eigenen dazu.
- **Nur Anordnung speichern / laden** als `.json`. Die letzte Anordnung wird beim Schließen gemerkt.
- **Stückliste** (auch als CSV), **alle Teile als STEP** (jede Variante einmal, dazu Verbinder und
  Verriegelung) und **Anordnung als STEP** (eine Baugruppe in Einbaulage, wahlweise mit Lochplatte).
- **Gewähltes Teil als STEP** (Strg+E): nur das angeklickte Teil – Unterteil und Deckel (in Drucklage), Name
  frei wählbar.
- **VR-Ansicht** der ganzen Anordnung – mit Laser und Handmenü lässt sich dort alles bearbeiten (siehe unten).

Jedes Teil wird einmal im Hintergrund berechnet und als Dreiecksnetz zwischengespeichert
(`%LOCALAPPDATA%\SkadisGenerator\netzcache`). Verschieben kostet danach keine Rechenzeit, und gespeicherte
Anordnungen öffnen sich sofort. Gerechnet wird in mehreren Prozessen gleichzeitig (etwa einer je
Prozessorkern, höchstens 8); solange das läuft, dreht sich oben links eine Sanduhr. Ein Wächter startet die
Prozesse neu, wenn zwei Minuten lang kein Ergebnis kommt, und rechnet nach einem zweiten Hänger nur noch in
einem Thread weiter.

## Kanal am Raster zeichnen

Knopf **„Kanal zeichnen …“** öffnet eine Draufsicht der Lochplatte (gleiche Größe wie in der Anordnung).

- **Links klicken / ziehen** zeichnet den Verlauf, **rechts** radiert, **Umschalt+Klick** zieht eine gerade
  Linie vom letzten Punkt, **Strg+Mausrad** zoomt, **Strg+Z** macht rückgängig.
- Beim Ziehen bleibt die Zeile bzw. Spalte gehalten (auch in VR), man rutscht also nicht seitlich ab. Erst wer
  um eine ganze Kanalbreite quer abweicht, biegt ab – so entsteht eine Ecke in einem Zug.
- Jedes gezeichnete Feld steht für einen Block von **Breite × Breite** Rasterfeldern (Breite in Spalten,
  senkrecht und waagerecht gleich, mindestens 2).
- **Raster:** ganze oder halbe Spalten/Zeilen. Mit halben kann der Kanal um ein halbes Feld versetzt liegen
  und Abzweige bekommen auch halbe Abgänge (10 mm-Schritte); gerade Stücke bleiben ganze Felder lang.
- Daraus wird automatisch: Ecke → **Winkel**, Abzweig → **T-Stück**, Kreuzung → **Kreuzung**, gerade
  Stücke → **Kabelkanal**. Die Arme eines Abzweigs werden so weit wie möglich zu seinen Abgängen – ein
  gezeichnetes T ist ein T-Stück. Begrenzt wird das durch das Druckbett; was übrig bleibt, wird zu geraden
  Kanälen, lange Stücke werden in gleich lange Teile geteilt.
- **Druckbett:** Drucker aus der Liste wählen (gängige Größen, u. a. Prusa, Creality und Bambu Lab A1 mini
  bis H3C; bei H2C/H2D zählt die Fläche für den Druck mit einer Düse) oder eigene Größe eingeben. Daraus wird
  berechnet, wie viele Felder ein gerades Stück bzw. ein Abzweig haben darf (3 mm Abstand zum Bettrand).
  Mit **„Teile auch schräg aufs Druckbett legen“** dürfen gerade Stücke diagonal liegen und werden länger.
- Gerade Stücke sind senkrecht mindestens 3, waagerecht mindestens 2 Felder lang (auf halben Spalten bei
  Breite 2 je ein Feld mehr, sonst passt kein Verbinder); die Abgänge werden so gewählt, dass keine zu
  kurzen Reste bleiben.
- Grau: Teile, die schon auf der Platte liegen. Rot: Teile würden sich überlappen, berühren sich ohne
  verbunden zu sein (die Wände ragen gut 1 mm über das Raster) oder sind zu kurz.
- **„Auf die Lochplatte übernehmen“** setzt die Teile an genau diese Stelle der Anordnung. Tiefe stellt man
  im Zeichenfenster ein, Rückwand, Plattendicke und angeschnittene Langlöcher kommen aus dem Teil-Editor.

## Verlauf planen

![Verlauf planen](docs/planen_de.png)

Knopf **„Verlauf planen …“**: Hier wird nicht Feld für Feld gemalt, sondern der ganze Verlauf vorab geplant.
Die bisherigen Fenster bleiben daneben bestehen.

- **Kanal:** Linien sind die **Mitte** der Kanäle, nur waagerecht oder senkrecht. Links klicken = Anfang,
  nächster Klick = Ende der Strecke, weitere Klicks zeichnen weiter; Doppelklick, Esc oder rechts klicken
  beenden den Linienzug, rechts auf eine Strecke klicken löscht sie.
- Erst beim **Übernehmen** entscheidet das Programm anhand der eingestellten Kanalbreite: Ecke → Winkel,
  Abzweig → T-Stück, Kreuzung → Kreuzung, sonst gerade Kanäle. Die **Arme** werden so lang, wie das Druckbett
  erlaubt – jeder Arm mit eigener Länge –, und der Stoß zwischen zwei Abzweigen liegt möglichst mittig.
  Reichen die Arme nicht, kommen gleich lange gerade Stücke dazwischen.
- **Vorhandene Kanäle** erscheinen als gestrichelte Mittellinien. Trifft eine neue Linie darauf, wird dort
  nachträglich ein Kreuz, T-Stück oder Winkel eingefügt – auch bei anderer Kanalbreite (der Abzweig bekommt
  je Richtung die passende Breite); die betroffenen Teile werden neu aufgeteilt und ersetzt.
- **Gehäuse-Umriss:** Eckpunkte setzen (waagerecht, senkrecht oder 45°), ein Klick auf den Startpunkt oder
  ein Doppelklick schließt den Umriss. Die Fläche darin wird zu **einem** Gehäuse in genau dieser Form
  (Rückwand, Wände mit Rastwulst, Deckel mit Rastzungen, Langlöcher im Raster). Kanäle, die an einer geraden
  Gehäusewand enden, werden dort angeschlossen. Ist das Gehäuse zu groß fürs Druckbett, wird es rot markiert
  (es wird nicht geteilt).
- **Platine im Gehäuse:** Vorlage (auch „Keine Platine“), Drehung, Bolzenhöhe, Befestigung und Bauteilhöhe wie im Teil-Editor. Die
  Lage sucht das Programm selbst (möglichst mittig im Gehäuse – bei schrägen Umrissen in der Mitte der
  Fläche –, frei von Wänden, Schrägen und Rastzungen); sie ist im Plan gestrichelt mit den Bolzen eingezeichnet. Passt die Platine nicht, wird das
  Gehäuse rot und die Begründung angezeigt.
- Grau: Teile, die schon auf der Platte liegen. Rot: Teile überlappen sich oder passen so nicht.

## Farbprofile

![Farbprofile](docs/farben_de.png)

Menü **„Farben“** im Anordnungsfenster: oben das Profil schnell wechseln, darunter **„Farbprofile bearbeiten …“**.

- Je eine Farbe für Lochplatte, Kanal, Winkel, T-Stück, Kreuzung, Gehäuse, Deckel, Gehäusedeckel, Verbinder,
  Verriegelung,
  Platinen-Vorschau und Hintergrund. Änderungen sind sofort in allen Fenstern zu sehen; „Abbrechen“ nimmt sie zurück.
- Für die Lochplatte gibt es Schnellknöpfe mit den drei IKEA-Farben **Weiß, Schwarz und Holz**.
- **„Standard“** sind die gewohnten Farben (blau / orange) und lassen sich nicht überschreiben – geänderte
  Farben mit **„Speichern unter …“** als eigenes Profil sichern. Eigene Profile: Speichern, Löschen,
  **Exportieren / Importieren** als `.json`-Datei.
- Das aktive Profil gilt auch in der VR-Ansicht und für die Farben in STEP-Baugruppen (Anordnung und
  „Baugruppe“ im Teil-Editor). Die Einzelteile zum Drucken bleiben ohne Farbe.

## VR-Ansicht

Knopf **„In VR-Brille ansehen“** zeigt die aktuelle Vorschau in einer VR-Brille (OpenXR, z. B. Quest 3
über Virtual Desktop oder SteamVR). Läuft SteamVR, wird SteamVR verwendet, sonst die in Windows aktive
OpenXR-Laufzeit. Beenden: Menütaste links, „VR beenden“ im Menü, Spiegelfenster schließen oder den Knopf
noch einmal drücken.

Aus der **Anordnung** gestartet, ist die VR-Ansicht mit dem Fenster verbunden: Alles, was in VR geändert
wird, ändert sich auch am Bildschirm (und umgekehrt).

- **Laser** am rechten Controller, **Trigger** = klicken. Teil anklicken wählt es, gedrückt halten zieht es
  über die Platte (rastet ein wie mit der Maus).
- **Menü über der linken Hand** (Stick links drücken: aus/ein), große Schrift, fünf Seiten:
  - **Bearbeiten:** Schritt ganz/halb, ◀ ▲ ▼ ▶ verschieben, 90° drehen, duplizieren, entfernen, rückgängig.
  - **Neu:** Art, Richtung, Breite, Länge bzw. Abgänge und Tiefe einstellen, „Auf die Platte setzen“.
  - **Zeichnen:** Kanal mit dem Laser direkt auf die Platte zeichnen (Malen/Radieren, Breite, Raster),
    Vorschau in den Farben des Zeichenfensters, „Auf die Lochplatte übernehmen“.
  - **Planen:** wie das Fenster „Verlauf planen“ – Kanal-Mittellinien und Gehäuse-Umrisse mit dem Trigger
    setzen (Setzen/Löschen), Breite, Raster, Gehäusetiefe und Platine einstellen, Linie beenden, Punkt
    zurück, Umriss schließen, „Auf die Lochplatte übernehmen“. Die Vorschau liegt auf der Platte; der
    Bildschirm zeigt alles mit.
  - **Ansicht:** Deckel abheben, Verbinder ausbauen; Deckel, Verbinder und Lochplatte getrennt ein-/ausblenden; Lochplatte
    durchsichtig oder deckend (wird gemerkt); Farbprofil wechseln;
    Wandbefestigung, Originalgröße, zurücksetzen, beenden.

| Controller | Funktion |
|---|---|
| Greiftaste | greifen: drehen und verschieben (beide Greiftasten: zusätzlich vergrößern/verkleinern) |
| Stick rechts ↑↓ / drücken | Größe / Originalgröße 1:1 |
| Stick links ←→ / drücken | um die Hochachse drehen / Hilfe bzw. Menü an/aus |
| A | Deckel ab / auf (animiert) |
| B | zurücksetzen |
| X | Lochplatte durchsichtig → deckend → aus |
| Y | Verbinder + Abdeckung aus- / einbauen (Verbinder erst 90° drehen, dann herausziehen) |
| Menü (links) | beenden |
| Trigger rechts | (Anordnung) im Menü klicken, Teil wählen und ziehen, zeichnen, planen |

Solange die Anordnung Teile berechnet, schwebt rechts unten im Blickfeld eine **3D-Sanduhr**.

## Kommandozeile

```
.venv\Scripts\python.exe skadis.py kanal    --spalten 2 --hoehe 200 [--tiefe 25] [--richtung vertikal|horizontal]
.venv\Scripts\python.exe skadis.py gehaeuse --spalten 5 --hoehe 120 [--tiefe 40] [--kabel unten:14x8] [--lueftung]
.venv\Scripts\python.exe skadis.py winkel   --spalten 2 --hoehe 40 [--richtung unten_rechts|unten_links|oben_rechts|oben_links]
.venv\Scripts\python.exe skadis.py t_stueck --spalten 2 --hoehe 40 [--richtung unten|oben|links|rechts]
.venv\Scripts\python.exe skadis.py kreuz    --spalten 2 --hoehe 40 [--laenge-senkrecht 20] [--laenge-waagerecht 20]
```

| Parameter | Bedeutung |
|---|---|
| `--spalten` | Breite in Skadis-Spalten (20 mm je Spalte; ohne Seitenwände 0,4 mm schmaler → lückenlos aneinander setzbar, mit Seitenwänden 2,1 mm breiter) |
| `--hoehe` | Höhe an der Wand in mm (Vielfache von 20 mm passen lückenlos übereinander). Waagerechte Kanäle werden 2,1 mm höher – so hoch, wie ein senkrechter Kanal mit gleicher Rasterzahl breit ist |
| `--tiefe` | Aufbautiefe ohne Deckel in mm (min. ca. 17 mm wegen Klickmechanik) |
| `--boden` | Stärke der Rückwand (Standard 3 mm); an jedem Langloch wird sie per runder Mulde auf die Klemmdicke des Verbinders gedünnt |
| `--platte` | Dicke der Skadis-Lochplatte (Standard 5 mm). Klemmdicke = 6,8 mm Steg − Platte − 0,1 mm |
| `--verbinder` | zusätzlich `verbinder.step` und `verriegelung.step` – je **ein** Stück in Drucklage (Anzahl im Slicer einstellen) |
| `--baugruppe` | zusätzlich `*_baugruppe.step`: Unterteil, Deckel und Verbinder in Einbaulage |
| `--richtung` | Kanal: Laufrichtung (Enden offen). Winkel: die beiden offenen Seiten. T-Stück: Richtung des Abzweigs |
| `--laenge-senkrecht` | Winkel/T-Stück/Kreuzung: Länge der senkrechten Abgänge in mm (Standard 20) |
| `--laenge-waagerecht` | Winkel/T-Stück/Kreuzung: Länge der waagerechten Abgänge in mm (Standard 20) |
| `--kabel` | Kabelöffnung an der Rückwand-Seite einer Wand: `wand:BreitexHöhe[@Position]` (Wand: `unten`, `oben`, `links`, `rechts`), mehrfach möglich |
| `--lueftung` | Lüftungsschlitze im Deckel |
| `--angeschnitten` | zusätzlich unvollständige Langlöcher an offenen Enden/Ausgängen (ohne Verbinder) – zwei aneinandergesetzte Teile ergänzen sich dort zu einem ganzen Langloch |
| `--versatz-x`, `--versatz-y` | Teil auf der Lochplatte verschieben, mm (+ = rechts/oben; 10 = halbe, 20 = ganze Spalte bzw. Zeile) – die Langlöcher wandern im Teil mit. Eine ganze Spalte ergibt dasselbe wie eine ganze Zeile, da Nachbarspalten im Skadis-Raster um eine Zeile versetzt sind |
| `--platine` | Gehäuse: Abstandsbolzen für eine Platine – Vorlage `rpi`, `rpi_zero`, `uno`, `mega`, Lochraster `lr70x50` (auch `lr80x20`, `lr70x30`, `lr60x40`, `lr80x60`, `lr90x70`, `lr120x80`, `lr150x90`) oder eigenes Lochbild `BxH:LXxLY` (Platine × Lochabstand in mm, z. B. `60x40:50x30`) |
| `--platine-lage`, `--platine-drehung` | Platinenmitte relativ zur Gehäusemitte `DX,DY` in mm; Drehung 0/90/180/270° gegen den Uhrzeigersinn |
| `--bolzen-hoehe`, `--befestigung`, `--bauteilhoehe` | Bolzenhöhe über der Rückwand (Standard 5 mm); `m3_einsatz`, `m25_einsatz`, `m2_einsatz`, `m3_schraube`, `m25_schraube`, `m2_schraube` (Standard passend zur Vorlage); Höhe der Bauteile über der Platine (Prüfung gegen den Deckel) |
| `--name`, `--ordner` | Dateiname / Ausgabeordner (Standard `ausgabe/`) |

## Winkel, T-Stück und Kreuzung

Verbinden senkrechte und waagerechte Kanäle. Jede offene Seite hat einen **Abgang**:

| Einstellung | Bedeutung |
|---|---|
| Breite senkr. Abgang | `--spalten` – so breit wie ein senkrechter Kanal mit gleicher Spaltenzahl (Spalten × 20 + 2,1 mm) |
| Breite waagr. Abgang | `--hoehe` – so hoch wie ein waagerechter Kanal gleicher Höhe (Höhe + 2,1 mm) |
| Länge senkr. Abgänge | ab Rasterkante des waagerechten Abgangs (dessen Wand-Zugabe von 1,05 mm zählt nicht mit) |
| Länge waagr. Abgänge | ab Rasterkante des senkrechten Abgangs (dessen Seitenwand-Zugabe von 1,25 mm zählt nicht mit) |

Mit Längen in **Vielfachen von 20 mm** schließt der nächste Kanal im Skadis-Raster an (0,4 mm Fuge wie
bei den Kanälen). Die Langlöcher liegen in derselben Rasterlage wie beim waagerechten Kanal gleicher Höhe.
Die Wände der Abgänge tragen Rastwulst und Deckelzungen wie ein normaler Kanal.

Länge 0 ergibt den kompakten Abzweig ohne Abgänge. Dann sind die Wände an den Innenecken zu kurz für eine
Rastzunge, und dort steht eine Eckstütze (6 × 6 mm) mit Loch Ø 3,1; ein Stift Ø 3 am Deckel greift hinein
und zentriert den Deckel. Soll der Stift klemmen, `STIFT_LOCH` in `skadis.py` verkleinern.
Achtung: Eine Kreuzung mit Länge 0 hat gar keine Rastung – der Deckel sitzt nur auf den vier Stiften.

## Verbinder und Verriegelung

Befestigt wird mit einem I-förmigen Drehverbinder (runder Steg Ø 5 × 6,8 mm, Flansche 15 × 4,95 mm,
3,0 / 3,85 mm dick) und einer Verriegelung (Scheibe Ø 17,5 × 3,8 mm mit Flansch-Nut, zwei Zapfen 7,8 mm
lang). Beide Teile lassen sich mit `--verbinder` bzw. dem Haken in der Oberfläche als STEP exportieren –
je ein Verbinder (liegt flach) und eine Verriegelung (gewölbte Oberseite aufs Bett, Zapfen nach oben).

Montage:
1. Verbinder von innen durch Langloch von Teil und Lochplatte stecken – **dünner Flansch bleibt im Teil**,
   dicker Flansch geht hinter die Lochplatte.
2. Um 90° drehen, beide Flansche liegen quer.
3. Verriegelung aufstecken: Nut über den Flansch, Zapfen ins Langloch → Verbinder verriegelt und mittig.

Um jedes Langloch ist ein runder Freiraum (Ø 18,1 mm) bis auf die Klemmdicke ausgespart. Er liegt immer
ganz innerhalb der Wände – die Wände bleiben überall voll. Dafür sind Teile mit Seitenwänden (Gehäuse,
senkrechter Kanal) je Seite 1,25 mm breiter als das Raster (Breite = Spalten × 20 + 2,1 mm) und können
deshalb nicht in direkt benachbarten Spalten nebeneinander sitzen. Waagerechte Kanäle (und der waagerechte
Abgang der Abzweige) sind entsprechend 2,1 mm höher, also genauso breit wie ein senkrechter Kanal mit
gleicher Rasterzahl. Beim Gehäuse halten die Langlöcher oben/unten entsprechend Abstand zur Wand.

Beide STEP-Dateien liegen schon in Drucklage (ohne Stützen druckbar).
Feinmaße (Rastwulst, Zungendicke, Spiel, Langloch-Toleranz) stehen oben in `skadis.py`.

## Dateien

| Datei | Inhalt |
|---|---|
| `skadis.py` | Geometrie (CadQuery) und Kommandozeile |
| `skadis_gui.py` | Start und Teil-Editor (PySide6 + VTK) |
| `anordnung.py` | Anordnung auf der Lochplatte (Hauptfenster) |
| `kanal_zeichnen.py` | Kanalverlauf am Raster zeichnen und in Teile zerlegen |
| `kanal_plan.py` | Verlauf planen: Mittellinien und Gehäuse-Umrisse, Zerlegung in Teile |
| `sanduhr.py` | animierte Sanduhr („wird berechnet“) |
| `vr_ansicht.py` | VR-Ansicht (OpenXR über pyopenxr), eigener Prozess |
| `vr_menue.py` | Handmenü der VR-Anordnung (Pillow) |
| `vr_steuerung.py` | Verbindung Anordnung ↔ VR-Ansicht (TCP nur auf 127.0.0.1) |
| `farben.py` | Farbprofile (Dialog, Speichern / Laden, Import / Export) |
| `symbole.py` | Farbige Symbole auf Knöpfen und Menüeinträgen |
| `i18n.py` | Übersetzungen Deutsch / Englisch |

## Lizenz

[MIT](LICENSE)
