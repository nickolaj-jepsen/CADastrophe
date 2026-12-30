# x52-docks

Swaps a Saitek X52 joystick with the handbrake on the raised right rail of a GT Omega
PRIME Lite. Each stands on a printed foot of its own, and both feet drop straight down
into the same dock. The throttle stays on the left on two posts and a strut.

To swap: pull the orange lever down, lift one unit out, lower the other in and push
until the lever snaps up. No tools.

**Nothing has been printed yet.** The strength is only estimated, and several sizes are
guesses from photos.

## Measure first

| What | Drawn as | If it differs |
|---|---|---|
| X52's two through-holes, across and along | 150 × 150 mm | The joystick's slots take 143 to 156 mm each way. For the throttle, set `hole_dx`. The posts slide to suit the other way |
| X52's base thickness at those holes | not drawn | Decides the length of the M4 screws |
| T-slot depth in both rails | more than 10.4 mm | Add a washer under each M8 |
| Handbrake's base plate | 6 mm | M8×20 is long enough up to 6 mm, without a washer at the nut |
| Throttle's front screw to the wheel upright | 190 mm | `strut_run` |
| Shifter plate above the rail | 57 mm | 58 mm is the most that goes under the joystick |

The M4 screws need the base's thickness plus 16 mm for the joystick, or plus 18 mm for
the throttle. In the joystick, no more than 3 mm of screw may stick out past the nut.

## Print

| Part | Copies | Time | PLA |
|---|---|---|---|
| `fit-test` | 1 | 0 h 50 | 22 g |
| dock (the project's own file) | 1 | 1 h 52 | 63 g |
| `lever` | 1 | 0 h 27 | 10 g |
| `brake-foot` | 1 | 1 h 55 | 58 g |
| `stick-foot` | 1 | 4 h 54 | 169 g |
| `throttle-post` | 2 | 2 h 29 each | 96 g each |
| `throttle-strut` | 1 | 0 h 31 | 12 g |

That is about 505 g and 14.6 hours, plus the fit test. `scad slice x52-docks --part
<part>` makes a Studio project for a Bambu Lab A1 with each part's own walls and infill.
They matter: the dock, the lever and both feet are solid, the posts are nearly hollow.
Everything prints as exported, without supports or brim.

A post only just fits the bed. Its bounding box reaches into the A1's rear right corner,
so the nozzle isn't checked for blobs after layer 3.

**Print the fit test first.** Both wedges should drop into the pocket slice and seat
without wobble. Raise `fit` if one sits too high, lower it if one rattles.

## Assembly

1. Put the spring in the dock's round seat, press the lever's tail against it and push
   the M5×40 through from the seat's side. Tighten the lock nut only until the lever
   still snaps by itself, both open and shut.
2. Bolt the dock to the raised rail's inner face, its top just below the rail's top.
   3 to 4 Nm: more crushes the plastic.
3. Hook both posts over the left rail. Drop a washer and an M8×20 into each deep hole
   and turn them from above. Leave them loose.
4. Bolt the strut to the wheel upright, with its other end under the front post.
5. Screw the throttle to the posts through its own base. The front screw also holds the
   strut. Then tighten everything.
6. Bolt the handbrake to its foot, heads below and nuts above the plate.
7. Screw the joystick to its foot through its front left and rear right holes.
8. Rub candle wax on the feet's bearing spots, so that they don't jam.
9. Leave a loop in both cables, long enough to lift a unit out and set it aside.

The reasons behind the design are in [SPEC.md](SPEC.md).
