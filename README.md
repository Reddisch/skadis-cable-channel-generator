# Skadis Cable Channels & Enclosures – STEP Generator

**English** | [Deutsch](README.de.md)

> [!NOTE]
> **Created with AI:** This project was developed with the help of AI (Claude by Anthropic, via
> Claude Code) – code, tests and documentation.

> [!TIP]
> **Test print:** A vertical channel (2 columns, 100 mm) with lid plus connector and lock have been printed
> and fit (lid snap, connector clamping, slots). Elbow, T-piece, cross and enclosure use the same
> dimensions but have not been printed themselves yet. Fine dimensions are at the top of `skadis.py`.

Parametric generator for **cable channels, elbows, T-pieces, crosses and enclosures** with snap-on lids
for the IKEA SKÅDIS pegboard. Output is **STEP** (base and lid, already in print orientation), with a
3D preview including pegboard and connectors and an optional **VR view**.

![Interface](docs/gui_en.png)

- Vertical or horizontal channels, enclosures with cable openings and ventilation slots
- Elbow, T-piece and cross with adjustable branch width and length
- Dimensions either on the Skadis grid (rows / columns of 20 mm) or in mm
- Lid with flexible snap tongues (chamfer at the root against breaking)
- Mounting with a twist connector and lock, both also exportable as STEP
- Interface in English and German (menu "Language / Sprache")

Not affiliated with IKEA. SKÅDIS is a trademark of Inter IKEA Systems B.V.

## Installation (Windows)

1. Install [Python 3.12](https://www.python.org/downloads/) (tested with 3.12).
2. Run `install.bat` – creates `.venv` and installs the packages from `requirements.txt`
   (CadQuery, PySide6, pyopenxr …, a few hundred MB).
3. Start with `Skadis_Generator.bat`.

## Interface

Enter the parameters on the left – the 3D preview on the right updates automatically.
Mouse: left drag = rotate, wheel = zoom, middle or Shift+left = pan.
The last used values are remembered when closing.

- **Dimensions in Skadis grid** (default): height and branch lengths in rows / columns of 20 mm instead of
  mm. Depth, back wall and cable openings stay in mm. Switching converts the values.
- **View:** show/hide lid, pegboard, connectors and covers individually. Sliders lift the lid and the
  covers; the connector slider turns the connectors by 90° in the first quarter (unlock) and then pulls
  them out.
- **Export:** `*_unterteil.step` (base) and `*_deckel.step` (lid), optionally an assembly in mounted
  position and one connector + one lock.

## VR view

The button **"View in VR headset"** shows the current preview in a VR headset (OpenXR, e.g. Quest 3 via
Virtual Desktop or SteamVR). If SteamVR is running it is used, otherwise the OpenXR runtime active in
Windows. The current state is taken over; start again after changes. Quit: left menu button, close the
mirror window or press the button again.

| Controller | Function |
|---|---|
| Grip | grab: rotate and move (both grips: also scale) |
| Right stick ↑↓ / press | size / real size 1:1 |
| Left stick ←→ / press | rotate around the vertical axis / help on/off |
| A | lid off / on (animated) |
| B | reset |
| X | pegboard on / off |
| Y | remove / insert connectors + covers (connectors first turn 90°, then pull out) |
| Menu (left) | quit |

## Command line

Parameter names and values are German (`kanal` = channel, `gehaeuse` = enclosure, `winkel` = elbow,
`t_stueck` = T-piece, `kreuz` = cross; `unten/oben/links/rechts` = bottom/top/left/right).

```
.venv\Scripts\python.exe skadis.py kanal    --spalten 2 --hoehe 200 [--tiefe 25] [--richtung vertikal|horizontal]
.venv\Scripts\python.exe skadis.py gehaeuse --spalten 5 --hoehe 120 [--tiefe 40] [--kabel unten:14x8] [--lueftung]
.venv\Scripts\python.exe skadis.py winkel   --spalten 2 --hoehe 40 [--richtung unten_rechts|unten_links|oben_rechts|oben_links]
.venv\Scripts\python.exe skadis.py t_stueck --spalten 2 --hoehe 40 [--richtung unten|oben|links|rechts]
.venv\Scripts\python.exe skadis.py kreuz    --spalten 2 --hoehe 40 [--laenge-senkrecht 20] [--laenge-waagerecht 20]
```

| Parameter | Meaning |
|---|---|
| `--spalten` | Width in Skadis columns (20 mm each; without side walls 0.4 mm narrower → can be placed side by side without gaps, with side walls 2.1 mm wider) |
| `--hoehe` | Height on the wall in mm (multiples of 20 mm stack without gaps). Horizontal channels become 2.1 mm taller – as tall as a vertical channel with the same grid count is wide |
| `--tiefe` | Depth without lid in mm (min. approx. 17 mm because of the snap mechanism) |
| `--boden` | Back wall thickness (default 3 mm); at each slot it is thinned to the connector's clamping thickness by a round recess |
| `--platte` | Thickness of the Skadis pegboard (default 5 mm). Clamping thickness = 6.8 mm shaft − board − 0.1 mm |
| `--verbinder` | also `verbinder.step` and `verriegelung.step` – **one** of each in print orientation (set the quantity in the slicer) |
| `--baugruppe` | also `*_baugruppe.step`: base, lid and connectors in mounted position |
| `--richtung` | Channel: running direction (ends open). Elbow: the two open sides. T-piece: direction of the branch |
| `--laenge-senkrecht` | Elbow/T-piece/cross: length of the vertical branches in mm (default 20) |
| `--laenge-waagerecht` | Elbow/T-piece/cross: length of the horizontal branches in mm (default 20) |
| `--kabel` | Cable opening at the back-wall side of a wall: `wall:WIDTHxHEIGHT[@position]` (wall: `unten`, `oben`, `links`, `rechts`), can be repeated |
| `--lueftung` | Ventilation slots in the lid |
| `--angeschnitten` | also partial slots at open ends/outlets (no connector) – two parts placed next to each other complete them to a whole slot |
| `--versatz-x`, `--versatz-y` | Move the part on the pegboard, mm (+ = right/up; 10 = half, 20 = whole column or row) – the slots in the part move along. A whole column gives the same as a whole row, because neighbouring columns in the Skadis grid are offset by one row |
| `--name`, `--ordner` | File name / output folder (default `ausgabe/`) |

## Elbow, T-piece and cross

They connect vertical and horizontal channels. Each open side has a **branch**:

| Setting | Meaning |
|---|---|
| Width vert. branch | `--spalten` – as wide as a vertical channel with the same number of columns (columns × 20 + 2.1 mm) |
| Width horiz. branch | `--hoehe` – as high as a horizontal channel of the same height (height + 2.1 mm) |
| Length vert. branches | from the grid edge of the horizontal branch (its 1.05 mm wall allowance does not count) |
| Length horiz. branches | from the grid edge of the vertical branch (its 1.25 mm side-wall allowance does not count) |

With lengths in **multiples of 20 mm** the next channel joins on the Skadis grid (0.4 mm gap as with the
channels). The slots lie in the same grid position as on a horizontal channel of the same height.
The branch walls carry snap bead and lid tongues like a normal channel.

Length 0 gives the compact junction without branches. The walls at the inner corners are then too short for
a snap tongue, so a corner post (6 × 6 mm) with a Ø 3.1 hole stands there; a Ø 3 pin on the lid engages
and centers the lid. For a press fit, reduce `STIFT_LOCH` in `skadis.py`.
Note: a cross with length 0 has no snap at all – the lid only sits on the four pins.

## Connector and lock

Parts are mounted with an I-shaped twist connector (round shaft Ø 5 × 6.8 mm, flanges 15 × 4.95 mm,
3.0 / 3.85 mm thick) and a lock (disc Ø 17.5 × 3.8 mm with flange groove, two pins 7.8 mm long). Both can
be exported as STEP with `--verbinder` or the checkbox in the interface – one connector (lying flat) and
one lock (domed top on the bed, pins up).

Assembly:
1. Push the connector from inside through the slot of the part and the pegboard – **the thin flange stays
   inside the part**, the thick flange goes behind the pegboard.
2. Turn by 90°, both flanges lie across.
3. Put on the lock: groove over the flange, pins into the slot → connector locked and centered.

Around each slot a round recess (Ø 18.1 mm) is cut down to the clamping thickness. It always lies entirely
within the walls – the walls stay solid everywhere. For this, parts with side walls (enclosure, vertical
channel) are 1.25 mm wider than the grid on each side (width = columns × 20 + 2.1 mm) and therefore cannot
sit in directly adjacent columns. Horizontal channels (and the horizontal branch of elbows/T-pieces/crosses)
are correspondingly 2.1 mm taller, i.e. exactly as wide as a vertical channel with the same grid count.
In enclosures the slots keep a corresponding distance from the top/bottom wall.

Both STEP files are already in print orientation (printable without supports).
Fine dimensions (snap bead, tongue thickness, clearance, slot tolerance) are at the top of `skadis.py`.

## Files

| File | Content |
|---|---|
| `skadis.py` | Geometry (CadQuery) and command line |
| `skadis_gui.py` | Interface (PySide6 + VTK) |
| `vr_ansicht.py` | VR view (OpenXR via pyopenxr), separate process |
| `i18n.py` | Translations German / English |

## License

[MIT](LICENSE)
