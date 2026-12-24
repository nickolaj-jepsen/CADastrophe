# Magnet puck — design spec

Ported from a Claude 3D Builds design ("Magnet puck bag holder"). All units
millimetres. Status: **modelled, geometry-verified, not printed**.

## Frames

- **Wall frame** (all the maths): the puck's back on y = 0, +Y into the panel,
  Z up, origin at the centre of the hole the puck hooks into.
- **Print frame** (what is exported): smooth front on z = 0, hook up.
  `up(thick) xrot(90)` takes wall to print.

Front-down is the only orientation that keeps the pocket open upward and needs
no supports. Its cost is that an outward pull loads the hook across the layers,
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

## Changes from the source design

None to the shape: a boolean diff leaves about 1 mm³ each way out of 2017 mm³,
all from how curves are faceted. The thickness now follows `magnets`, `mag_t`
and `skin`, where the source had it as a separate number.

## Checks

- `collide` renders empty with the puck at rest and with its lip lifted by up to
  14°, which is enough to load a bag. It holds for 1–2.7 mm sheet and
  9.5–10.5 mm holes at the full 14°.
- A path search on the hook's side view, taken at its flanks where the hole is
  tightest, finds how far the lip must lift before the puck can come out:

| Sheet / hole | Lip lift to unhook |
|---|---|
| 1 / 10 | 17° |
| 1.5 / 10 | 20° |
| 2 / 10 | 22° |
| 2.7 / 10 | 26° |
| 2 / 9.5 | 25° |
| 2 / 10.5 | 20° |

## Load estimates

From the source design, for two N35 rings and solid PLA. None of it has been
measured on a real puck.

| Case | Estimate |
|---|---|
| Magnet pull through a bag | 1.3 kg |
| Downward tug that frees a bag | 1–1.8 kg |
| Outward pull that frees a bag | 0.2–0.65 kg |
| Hook, 3 kg yank down | 4.5× margin |
| Hook, 3 kg pull outward | 3.4× margin |

The outward range is wide because a hand calculation and the simulation, which
uses a stiff bag, disagree. Wind was not simulated. The hook margins leave out
infill, sudden jerks, heat, creep and the glue joint.
