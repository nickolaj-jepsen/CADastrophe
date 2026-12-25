# Magnet puck — design spec

The glued version is ported from a Claude 3D Builds design ("Magnet puck bag
holder"); the slot version was made here. All units millimetres. Status: **modelled, geometry-verified, not printed**.

## Frames

- **Wall frame** (all the maths): the puck's back on y = 0, +Y into the panel,
  Z up, origin at the centre of the hole the puck hooks into.
- **Print frame** (what is exported): smooth front on z = 0, hook up.
  `up(thick) xrot(90)` takes wall to print.

Front-down is the only orientation that needs no supports. On its side, the hook
would start 7.5 mm above the bed, since the magnets need the puck wider than the
hook. Its cost is that an outward pull loads the hook across the layers,
which is why the hook's root is sloped.

## Interfaces

| Feature | Value | Source |
|---|---|---|
| Panel hole diameter | 10 | measured; 9.5–10.5 checked |
| Panel hole spacing | 14, staggered 60° | **read off a photo**; `reach` follows it |
| Sheet thickness | 2 | guess; 1–2.7 checked |
| Magnet | ⌀17 × 2, ⌀5 hole, neodymium | the user's own; the grade is unknown |
| Folded bag corner | 0.3 thick | guess |

The magnet is centred on a hole on purpose. A ⌀17 ring around a ⌀10 hole has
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

## Changes from the source design

None to the shape of the glued version: a boolean diff leaves about 1 mm³ each way out of 2017 mm³,
all from how curves are faceted. The thickness now follows `magnets`, `mag_t`
and `skin`, where the source had it as a separate number.

## Checks

- `collide` renders empty with the puck at rest and with its lip lifted by up to
  14°, which is enough to load a bag. It holds for 1–2.7 mm sheet and
  9.5–10.5 mm holes at the full 14°.
- `insert` renders empty: one to three magnets slide in with the catch pressed
  aside. With the catch left up they collide with it, as they should.
- PrusaSlicer bridges the roof wall to wall. It still warns about the long bridge.
- A path search on the hook's side view, taken at its flanks where the hole is
  tightest, finds how far the lip must lift before the puck can come out:

| Sheet / hole | Lip lift to unhook |
|---|---|
| 1 / 10 | 16° (glued 17°) |
| 1.5 / 10 | 19° (glued 20°) |
| 2 / 10 | 22° |
| 2.7 / 10 | 26° |
| 2 / 9.5 | 25° |
| 2 / 10.5 | 20° |

## Load estimates

From the source design, for the glued version with two N35 rings and solid PLA. None of it has been
measured on a real puck.

| Case | Estimate |
|---|---|
| Magnet pull through a bag | 1.3 kg |
| Downward tug that frees a bag | 1–1.8 kg |
| Outward pull that frees a bag | 0.2–0.65 kg |
| Hook, 3 kg yank down | 4.5× margin |
| Hook, 3 kg pull outward | 3.4× margin |

The slot's roof widens the gap to the steel from 0.3 to 0.7. A charge model of the
stack on thick steel then gives 70% of the pull with two magnets and 99% with
three. A bridge that sags 0.2 brings that to 60% and 86%. The panel is thin and
perforated, so a third magnet will add less than this. Scale the first three rows
by about two thirds for two magnets in the slot, which gives a pull of about
0.9 kg. Snatching the puck off with three times that pull puts about 2 MPa of
shear on the roof.

The outward range is wide because a hand calculation and the simulation, which
uses a stiff bag, disagree. Wind was not simulated. The hook margins leave out
infill, sudden jerks, heat, creep and the glue joint.
