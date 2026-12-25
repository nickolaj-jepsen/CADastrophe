# Magnet puck — design spec

The glued version is ported from a Claude 3D Builds design ("Magnet puck bag
holder"); the slot and the press pad were made here. All units millimetres.
Status: **modelled and geometry-verified; an earlier glued puck was printed, this
shape was not**.

## Frames

- **Wall frame** (all the maths): the puck's back on y = 0, +Y into the panel,
  Z up, origin at the centre of the hole the puck hooks into.
- **Print frame** (what is exported): smooth front on z = 0, hook up.
  `up(thick) xrot(90)` takes wall to print.

Front-down is the only orientation that needs no supports. On its side, the hook
would start almost 8 mm above the bed, since the magnets need the puck wider than the
hook. Its cost is that an outward pull loads the hook across the layers,
which is why the hook's root is sloped.

## Interfaces

| Feature | Value | Source |
|---|---|---|
| Panel hole diameter | 10 | measured; the same hook checked in 9.7–10.5 |
| Panel hole spacing | 14, staggered 60° | **read off a photo**; `reach` follows it |
| Sheet thickness | 2 | guess; 1–2.7 checked |
| Magnet | ⌀17.5–18 × 2.5, ⌀5 hole, neodymium | the user's own, remeasured: two are 5 thick and pressed tightly into a 17.4 pocket; the grade is unknown |
| Folded bag corner | 0.3 thick | guess |

The magnet is centred on a hole on purpose. A ⌀18 ring around a ⌀10 hole has
steel behind most of its face, while midway between holes it would lose more to
the three around it.

## Holding the magnets

`hold = "slot"` (the default) needs no glue. The magnets pull towards the panel,
so a roof on that side holds them by itself, and only a light catch is needed
against sliding out sideways.

| Feature | Value | Why |
|---|---|---|
| Roof | 0.4, two layers | Thinnest that still has a layer above the bridged one |
| Slot height play | 0.4 | Room for the roof to sag, and for magnets a little over size |
| Catch | stands 0.6 in the way | More than a magnet's rounded edge |
| Tongue | 11 × 8 × 1.4 | Bends 0.6 with about 7 N and 1.0% strain |
| Roof edge | 0.7 past the magnets | Ends over solid wall, so its strands have anchors |
| Fingernail slope | starts 2 below the slot | Leaves wall for the roof's strands to land on; 0.9 was too little |
| Hook | 0.2 nearer the front | Meets the sheet exactly as in the glued version |

`hold = "glue"` is the open pocket.

## Press pad

The first print showed that a lip is too hard to lift with cold hands or gloves.
Now the puck rocks about its back edge, level with the hook, and a pad above the
hook works it.

- The back slopes away by `press` = 16° and lands flat on the panel there. Bag
  loading needs 14°, which opens the bottom by about 7 mm.
- The stop is below the unhooking angle on sheet of 1.5 mm or more with 10 holes,
  or 2 mm sheet with holes up to 10.2. In larger holes the puck can come out before
  the stop, but only if it is also drawn several millimetres off the panel, which a
  pressing thumb opposes. For a panel with larger holes, set `hole_d`, which
  resizes the hook.
- The pad does not keep the puck from being hooked in or taken off, since the puck
  can first be drawn out from the panel.
- The pad's length follows the puck's thickness: 18 above the hook's hole centre
  in the slot version, 15 in the glued one. By leverage, a thumb needs roughly the
  magnets' pull, or about 1.3 times that on the shorter glued puck.
- The hook's lower back corner is cut away from just behind the sheet. Before
  that, it pinched in tight holes at full tilt.

## Changes from the source design

The first port of the glued version matched the source to about 1 mm³. Since then
it has got the press pad, the trimmed hook corner and a pocket for the real
magnets.

## Checks

- `collide` renders empty with the puck at rest and rocked open by up to 15.5°, in
  both versions, on 1–2.7 mm sheet. The same hook in 9.7 and 10.5 holes
  (`panel_d`) is clear at the 14° that loads a bag, and gets tight at 9.5. The
  puck hangs about 1 mm low in its hole and climbs as it opens, and the ghost
  follows a path that a search over all positions found free.
- `insert` renders empty: one to three magnets slide in with the catch pressed
  aside. With the catch left up they collide with it, as they should.
- PrusaSlicer bridges the roof wall to wall. It still warns about the long bridge.
- A path search on the hook's side view, taken at its flanks where the hole is
  tightest, finds how far the bottom must swing before the puck can come out. Both versions
  give the same angles:

| Sheet / hole | Swing to unhook |
|---|---|
| 1 / 10 | 15° |
| 1.5 / 10 | 18° |
| 2 / 10 | 21° |
| 2.7 / 10 | 24° |
| 2 / 9.7 | 25° |
| 2 / 10.2 | 18° |
| 2 / 10.3 | 16° |
| 2 / 10.5 | 12–13° |

## Load estimates

From the source design, for a glued puck with two 17 × 2 N35 rings and solid PLA.
None of it has been measured on a real puck.

| Case | Estimate |
|---|---|
| Magnet pull through a bag | 1.3 kg |
| Downward tug that frees a bag | 1–1.8 kg |
| Outward pull that frees a bag | 0.2–0.65 kg |
| Hook, 3 kg yank down | 4.5× margin |
| Hook, 3 kg pull outward | 3.4× margin |

A charge model of the stack on thick steel scales the first three rows to the real
magnets, which are thicker. The slot's roof widens the gap to the steel from 0.3 to
0.7, or 0.9 if the bridge sags 0.2:

| Version | Scale | Pull |
|---|---|---|
| Glued, two magnets | 1.26 | 1.6 kg |
| Slot, two magnets | 0.91 (sagging 0.79) | 1.2 kg (1.0) |
| Slot, three magnets | 1.25 (sagging 1.10) | 1.6 kg (1.4) |

The panel is thin and perforated, so the thicker stacks will gain less than this.
Snatching the puck off with three times the pull puts 2–3 MPa of shear on the roof.

The outward range is wide because a hand calculation and the simulation, which
uses a stiff bag, disagree. Wind was not simulated. The hook margins leave out
infill, sudden jerks, heat, creep and the glue joint.
