# uniflag-wing — design spec

Successor to [uniflag](../uniflag/SPEC.md) for the same board, rail and firmware.
All units millimetres. Status: **modelled, geometry-verified, not printed**.

## What it changes

| Problem with uniflag | Here |
|---|---|
| Fingers do not fit the button slot | The rim beside the five right-hand buttons sits in front of the board only, open to the side and back |
| Bulky look | One front piece without screws; the wing falls back 45° toward the upright |
| 16 screws | 5: three to the rail, two between the parts. The board is held by springs |
| Cable runs in front and needs a special plug | It bends back behind the wing with a 25 radius, and an ordinary straight plug fits |

A–D on the rail side are covered; the firmware does not use them.

## Frames

Axes are the board's: X outboard, Y away from the driver, Z up, origin at the
board's bottom-left corner on its back face. The rail is yawed instead. On the
rail, `s` runs backwards along the face from its front corner and `d` out of it.

## Interfaces

| Feature | Value | Source |
|---|---|---|
| Board outline, holes, buttons | 204 × 204 × 2 | [uniflag docs](../uniflag/docs/) |
| Heights on the board's back | up to 8 | guess |
| USB plug | 35–40 × 11 × 14, cable ⌀5 | assumed envelope, not a measured plug |
| T-slots | s 20 and 60 | 8040 profile |

## Cable room

`rail_off = 51` leaves 3.6 between the rail and a 25-radius bend behind a 35 plug,
and 2.0 with a 40 plug bent at 20. This moves the panel about 14 back and 3
outboard compared with uniflag. The arm fills the 8.5 strip this opens between
wing and rail, which also hides the cable.

`yaw` works from 25° to 30°.

## Holding the board

The lower spring's 45° nose lifts the board and presses it on the lip. The side
spring presses the rail-side edge forward and the board outboard under the hook.
Solid stops beside the lower spring and 0.3 behind the board's upper rail-side
edge take a hard push. Both springs overlap the board as drawn, so the `collide`
check leaves them out.

By beam formulas the lower spring sees about 12 MPa with the board seated and
19 MPa pushed onto its stops, the side spring at most about 22 and 32 MPa. PETG
relaxes under a constant load, so some of the preload will fade.

A tooth near the outboard corner hooks into the arm's tip. Without it, a light
pull would bend the front around its two bolts. Its clearance is `tooth_gap`.

## Load estimate

Voxel FEA, 2 mm cells, solid PETG with E = 1900 MPa, held only under the M8
washers, parts treated as bonded at the M5s and the tooth. Load on the lower
outboard corner:

| Load | Bolts | Movement | Peak stress | Across layers |
|---|---|---|---|---|
| 5 N push | all three | 0.55 | 1.6 MPa | 0.7 MPa |
| 5 N push | rear two | 0.90 | 1.7 MPa | 1.0 MPa |
| 25 N down | all three | 1.16 | 3.4 MPa | 1.5 MPa |
| 25 N down | rear two | 1.29 | 3.6 MPa | 1.5 MPa |

Assumed strength is 45 MPa along the layers and 25 MPa across them. The model
rounds off sharp corners and leaves out play in the tooth, so a real part will
move somewhat more.

## Accepted trade-offs

- The front's edge beside the cable opening thins to about 1.6, behind the bevel.
- The bed-side edges of the lower spring thin to 1.2 from the squish relief.
- The rim beside the buttons is only 2.2 wide on the first layer, hence the brim.
- To pass the keyhole, the upper bolt can have at most 4.8 of thread past the rail
  face, against 5.6 once tight.
- A loose T-nut slides down the slot, so the arm must be held until the upper
  bolt is tight.

## Before the first print

`scad check` does not notice a region that starts printing in mid-air. An early
version of the arm had one, where the back plate meets the rail, so check the
sliced layers after changing the arm.
