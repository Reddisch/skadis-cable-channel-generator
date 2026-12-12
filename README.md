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
- Enclosures optionally with standoffs for a PCB (Raspberry Pi, Arduino or custom hole pattern)
- Elbow, T-piece and cross with adjustable branch width and length
- Dimensions either on the Skadis grid (rows / columns of 20 mm) or in mm
- Lid with flexible snap tongues (chamfer at the root against breaking)
- Mounting with a twist connector and lock, both also exportable as STEP
- Arrange parts on a Skadis pegboard (selectable size), with parts list and STEP export
- Click a cable channel route together on the Skadis grid – it is turned into channels, elbows,
  T-pieces and crosses automatically
- **Plan route:** draw the whole channel route as centre lines; the program picks elbows, T-pieces and
  crosses, makes the arms as long as the print bed allows and also inserts junctions into channels that are
  already on the board
- **Free-form enclosures:** draw an outline with horizontal, vertical and 45° edges, optionally with a
  circuit board – also in VR
- Parts are calculated in parallel on several CPU cores; an animated hourglass shows that work is in
  progress (a 3D hourglass in VR)
- Interface in English and German (menu "Language / Sprache")
- Colour profiles: your own colour for every part type, save and load profiles and share them as a file (menu "Colours")

Not affiliated with IKEA. SKÅDIS is a trademark of Inter IKEA Systems B.V.

## Installation (Windows)

1. Install [Python 3.12](https://www.python.org/downloads/) (tested with 3.12).
2. Run `install.bat` – creates `.venv` and installs the packages from `requirements.txt`
   (CadQuery, PySide6, pyopenxr …, a few hundred MB).
3. Start with `Skadis_Generator.bat`.

## Windows

- **Arrangement** (main window, opens at start): the pegboard with all parts, see below.
- **Part editor** (button "Set up part …"): set up a single part in detail, view it and export it as STEP;
  **"Add to arrangement"** puts it on the board.
- **Draw channel** (button "Draw channel …"): click a channel route together on the grid, see below.
- **Plan route** (button "Plan route …"): draw channels as centre lines and enclosure outlines, see below.

Closing the main window quits the program.

## Part editor

Enter the parameters on the left – the 3D preview on the right updates automatically.
Mouse: left drag = rotate, wheel = zoom, middle or Shift+left = pan.
The last used values are remembered when closing.

- **Dimensions in Skadis grid** (default): height and branch lengths in rows / columns of 20 mm instead of
  mm. Depth, back wall and cable openings stay in mm. Switching converts the values.
- **View:** show/hide lid, connectors, lock, pegboard and circuit board individually – with the "Show:"
  buttons right above the 3D view (blue = visible). Sliders lift the lid and the
  covers; the connector slider turns the connectors by 90° in the first quarter (unlock) and then pulls
  them out.
- **Export:** `*_unterteil.step` (base) and `*_deckel.step` (lid), optionally an assembly in mounted
  position and one connector + one lock.

- **Position on board:** move the part by whole or half columns/rows – the slots move along in the part.
  A whole column gives the same part as a whole row (neighbouring columns are offset by one row).
- **Partial slots at open ends:** additional incomplete slots at outlets that combine with the neighbouring
  part into a whole slot (no connector).
- **Standoffs for a PCB** (enclosures only): standoffs on the back wall for a PCB – template **"No circuit
  board"** (enclosure without standoffs, default) or the templates Raspberry Pi
  3/4/5, Raspberry Pi Zero, Arduino Uno, Arduino Mega 2560, perfboards in the standard sizes 80 × 20 to
  150 × 90 mm (holes Ø 2 mm, 2 mm from the edge; 90 × 70: holes Ø 3.2 mm, hole spacing 85 × 65 mm, M3; 70 × 50: hole spacing 68 × 46 mm, 70 × 30: 65 × 25 mm, 60 × 40: 55 × 35 mm) or a custom rectangle (board size and hole
  spacing). Rotation, position (centre relative to the enclosure centre), standoff height, fastening
  (M3/M2.5/M2 heat-set insert, pilot hole for self-tapping screws or M2 screw with hex nut) and component
  height can be set. With the nut, the hole goes through standoff and back wall and the nut sits in a hex
  pocket in the back (AF 4.3 × 1.9 mm); the back wall is automatically made at least 3.1 mm thick for it.
  Connectors in the way of a standoff are left out (no slot there); at least two must remain. **Find free
  position** places the PCB as centred in the enclosure as it fits. The generator checks
  that PCB and components fit beside the walls and under the lid, and that the PCB sits high enough above
  the connector locks.

## Arrangement on the pegboard

![Arrangement on the pegboard](docs/anordnung_en.png)

The main window shows a pegboard: IKEA 36 × 56, 56 × 56 or 76 × 56 cm or a custom size in columns/rows.
The IKEA boards have 17 × 27 (36 × 56 cm), 27 × 27 (56 × 56 cm) or 37 × 27 (76 × 56 cm) rows of holes, no
hole in any of the four corners and a 20 mm margin to the first hole centre. "Wall mount in the corner holes"
shows the round caps of the IKEA mounting (four hole positions near the corners); parts lying on them are marked.

**Several boards:** **"+ left / + right / + top / + bottom"** attaches a board of the same size to the
selected one; it snaps edge to edge. Two IKEA boards side by side give a continuous hole grid: exactly one
column or row of holes is missing at the joint and the checkerboard pattern carries on – parts may span the
joint. Slots of a part that lie exactly on the joint get no connector and no lock (view, VR, STEP, parts
list) – the position is still valid. Select a board in the
"Boards" list to change its size, move it by 2 cells (40 mm, the hole pattern stays the same) with ← → ↑ ↓ –
parts on it move along – or remove it. Save/load, drawing window, VR and STEP export (one pegboard per board)
take all boards into account.

- **Channel into enclosure:** if the open end of a channel, elbow, T-piece or cross meets an enclosure wall
  (flush or up to 2.5 mm into it), the enclosure is cut out there automatically: a pocket in the outer shape
  of the channel (with lid, 0.3 mm clearance) and a passage as wide as the cable space (below the lid
  tongues). This works for any number of channels from all sides; the spot no longer counts as an overlap.
  Such enclosures get the suffix `_anschl…` in their file name.

  ![Enclosure with channels from three sides (lids hidden)](docs/anschluss.png)

- **Show:** buttons above the 3D view show/hide lids, connectors, lock and pegboard individually
  (blue = visible).
- Parts come from the **part editor** ("Add to arrangement" places the part on a free spot) or from the
  **Draw channel** window (at exactly the drawn spot).
- **Click and drag a part** (otherwise left drag rotates the view), **arrow keys** move it, **Del** removes,
  **Ctrl+D** duplicates. Parts snap to whole or half columns/rows.
- **↻/↺ Rotate 90°** (key **R** / **Shift+R**): the part is regenerated as a rotated variant, because the
  board's slots are always vertical – a vertical channel becomes horizontal, the outlets of angle and T-pieces
  turn with it. Width in columns and length swap; lengths that are not a multiple of 20 mm are rounded to
  whole columns.
- At every position the part **automatically gets the matching slot position** so that its slots hit holes
  in the board. The parts list gives these variants their own file names (`…_versatz…`).
- Marked red: overlap with another part, sticking out over the board, connector without a board hole.
- **Save / open project** (menu "File", Ctrl+S / Ctrl+O) as a `.skadis` file: everything in one file –
  arrangement, joined boards, planned route, drawing, part editor, colour profiles and all settings
  (except language and folders). On loading, the file's colour profiles are added to your own.
- **Save / load arrangement only** as `.json`. The last arrangement is remembered when closing.
- **Parts list** (also as CSV), **all parts as STEP** (each variant once, plus connector and lock) and
  **arrangement as STEP** (one assembly in mounted position, optionally with the pegboard).
- **Selected part as STEP** (Ctrl+E): only the clicked part – base and lid (in print orientation), any
  file name.
- **VR view** of the whole arrangement – with laser and hand menu everything can be edited there (see below).

Each part is calculated once in the background and cached as a triangle mesh
(`%LOCALAPPDATA%\SkadisGenerator\netzcache`). Moving parts afterwards costs no computing time, and saved
arrangements open immediately. Several processes calculate at the same time (about one per CPU core, at
most 8); while they run, an hourglass turns in the top left corner. A watchdog restarts the processes if no
result arrives for two minutes, and after a second hang it carries on in a single thread.

## Drawing a channel on the grid

The button **"Draw channel …"** opens a top view of the pegboard (same size as in the arrangement).

- **Left click / drag** draws the route, **right** erases, **Shift+click** draws a straight line from the
  last point, **Ctrl+wheel** zooms, **Ctrl+Z** undoes.
- While dragging, the row or column is held (in VR too), so you do not slip sideways. Only moving a full
  channel width across turns the route – that way a corner is drawn in one stroke.
- Every drawn cell stands for a block of **width × width** grid cells (width in columns, the same vertically
  and horizontally, at least 2).
- **Grid:** whole or half columns/rows. With half ones the channel can be shifted by half a cell and
  junctions also get half branches (10 mm steps); straight pieces stay whole cells long.
- It is turned into: corner → **elbow**, branch → **T-piece**, crossing → **cross**, straight pieces →
  **cable channel**. The arms of a junction become its branches as far as possible – a drawn T is one
  T-piece. The limit is the print bed; what is left becomes straight channels, long pieces are split into
  parts of equal length.
- **Print bed:** pick a printer from the list (common sizes, including Prusa, Creality and Bambu Lab
  A1 mini to H3C; for H2C/H2D the single-nozzle area counts) or enter a custom size. From it the program
  works out how many cells a straight piece or a junction may have (3 mm clearance to the bed edge). With
  **"Parts may also lie diagonally on the print bed"** straight pieces may lie diagonally and get longer.
- Straight pieces are at least 3 cells long vertically and 2 horizontally (on half columns with width 2
  one cell more each, otherwise no connector fits); the branches are chosen so that no remainders that are
  too short are left.
- Grey: parts already on the board. Red: parts would overlap, touch without being connected (the walls
  stick out a bit more than 1 mm beyond the grid) or are too short.
- **"Put on the pegboard"** places the parts at exactly this spot of the arrangement. The depth is set in
  the drawing window; back wall, board thickness and cut-off slots come from the part editor.

## Plan route

![Plan route](docs/planen_en.png)

Button **"Plan route …"**: instead of painting cell by cell, the whole route is planned up front. The other
windows stay available as before.

- **Channel:** lines are the **centre** of the channels, horizontal or vertical only. Left click = start,
  next click = end of the segment, further clicks keep drawing; double click, Esc or right click finish the
  line, right-clicking a segment deletes it.
- Only on **"Put on the pegboard"** does the program decide, based on the channel width: corner → elbow,
  branch → T-piece, crossing → cross, otherwise straight channels. The **arms** get as long as the print bed
  allows – each arm with its own length – and the joint between two junctions lies as close to the middle
  as possible. If the arms are not enough, equally long straight pieces go in between.
- **Existing channels** show up as dashed centre lines. If a new line meets one, a cross, T-piece or elbow is
  inserted there afterwards – even with a different channel width (the junction gets the matching width in
  each direction); the affected parts are split up anew and replaced.
- **Enclosure outline:** place corners (horizontal, vertical or 45°); clicking the start point or a double
  click closes the outline. The area inside becomes **one** enclosure of exactly this shape (back wall, walls
  with snap bead, lid with snap tongues, slots on the grid). Channels ending at a straight enclosure wall are
  connected there. An enclosure too large for the print bed is marked red (it is not split).
- **Circuit board in the enclosure:** template (also "No circuit board"), rotation, standoff height, fastening and component height as
  in the part editor. The program finds the position itself (as centred in the enclosure as possible – for
  bevelled outlines in the centre of the area –, clear of walls, bevels and snap tongues); it is drawn dashed in the plan with its standoffs. If the board does
  not fit, the enclosure turns red and the reason is shown.
- Grey: parts already on the board. Red: parts overlap or do not fit like this.

## Colour profiles

![Colour profiles](docs/farben_en.png)

Menu **"Colours"** in the arrangement window: switch profiles quickly at the top, below is **"Edit colour profiles …"**.

- One colour each for pegboard, channel, elbow, T-piece, cross, enclosure, lid, enclosure lid, connector, lock,
  circuit board preview and background. Changes show up in all windows right away; "Cancel" undoes them.
- The pegboard has quick buttons for the three IKEA colours **white, black and wood**.
- **"Default"** holds the familiar colours (blue / orange) and cannot be overwritten – keep changed colours
  with **"Save as …"** as your own profile. Own profiles: save, delete, **export / import** as a `.json` file.
- The active profile also applies to the VR view and to the colours in STEP assemblies (arrangement and
  "assembly" in the part editor). The single parts for printing stay without colour.

## VR view

The button **"View in VR headset"** shows the current preview in a VR headset (OpenXR, e.g. Quest 3 via
Virtual Desktop or SteamVR). If SteamVR is running it is used, otherwise the OpenXR runtime active in
Windows. Quit: left menu button, "Quit VR" in the menu, close the mirror window or press the button again.

Started from the **arrangement**, the VR view is connected to the window: everything changed in VR also
changes on the screen (and vice versa).

- **Laser** on the right controller, **trigger** = click. Clicking a part selects it, holding drags it
  across the board (snaps like with the mouse).
- **Menu above the left hand** (press left stick: off/on), large text, five pages:
  - **Edit:** step whole/half, ◀ ▲ ▼ ▶ move, rotate 90°, duplicate, remove, undo.
  - **New:** set type, direction, width, length or branches and depth, "Put on the board".
  - **Draw:** draw a channel with the laser directly on the board (paint/erase, width, grid), preview in
    the colours of the drawing window, "Put on the pegboard".
  - **Plan:** like the "Plan route" window – place channel centre lines and enclosure outlines with the
    trigger (place/delete), set width, grid, enclosure depth and circuit board, end line, undo point, close
    outline, "Put on the pegboard". The preview lies on the board; the screen shows everything too.
  - **View:** lift lids, remove connectors; show/hide lids, connectors and pegboard separately; pegboard
    see-through or opaque (remembered); switch colour profile;
    wall mount, real size, reset, quit.

| Controller | Function |
|---|---|
| Grip | grab: rotate and move (both grips: also scale) |
| Right stick ↑↓ / press | size / real size 1:1 |
| Left stick ←→ / press | rotate around the vertical axis / help or menu on/off |
| A | lid off / on (animated) |
| B | reset |
| X | pegboard see-through → opaque → off |
| Y | remove / insert connectors + covers (connectors first turn 90°, then pull out) |
| Menu (left) | quit |
| Right trigger | (arrangement) click in the menu, select and drag parts, draw, plan |

While the arrangement is calculating parts, a **3D hourglass** floats in the lower right of your view.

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
| `--platine` | Enclosure: standoffs for a PCB – template `rpi`, `rpi_zero`, `uno`, `mega`, perfboard `lr70x50` (also `lr80x20`, `lr70x30`, `lr60x40`, `lr80x60`, `lr90x70`, `lr120x80`, `lr150x90`) or custom hole pattern `WxH:LXxLY` (board × hole spacing in mm, e.g. `60x40:50x30`) |
| `--platine-lage`, `--platine-drehung` | PCB centre relative to the enclosure centre `DX,DY` in mm; rotation 0/90/180/270° counter-clockwise |
| `--bolzen-hoehe`, `--befestigung`, `--bauteilhoehe` | Standoff height above the back wall (default 5 mm); `m3_einsatz`, `m25_einsatz`, `m2_einsatz`, `m3_schraube`, `m25_schraube`, `m2_schraube` (default matches the template); component height above the PCB (checked against the lid) |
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
| `skadis_gui.py` | Start and part editor (PySide6 + VTK) |
| `anordnung.py` | Arrangement on the pegboard (main window) |
| `kanal_zeichnen.py` | Draw a channel route on the grid and split it into parts |
| `kanal_plan.py` | Plan route: centre lines and enclosure outlines, splitting into parts |
| `sanduhr.py` | animated hourglass ("calculating") |
| `vr_ansicht.py` | VR view (OpenXR via pyopenxr), separate process |
| `vr_menue.py` | Hand menu of the VR arrangement (Pillow) |
| `vr_steuerung.py` | Connection arrangement ↔ VR view (TCP on 127.0.0.1 only) |
| `farben.py` | Colour profiles (dialog, save / load, import / export) |
| `symbole.py` | Colourful icons on buttons and menu entries |
| `i18n.py` | Translations German / English |

## License

[MIT](LICENSE)
