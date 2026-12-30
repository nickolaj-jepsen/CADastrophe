# x52-docks: design spec

Ported from a Claude 3D Builds design. All units millimetres. A boolean diff against
that design's own meshes leaves at most 0.15% of a part's volume on either side, most of
it in the joystick foot's two arms, whose twisted walls are up to 0.13 off. The
strength estimates below are for those meshes. **Nothing has been printed.**

## Interfaces

| Feature | Value | Source |
|---|---|---|
| Rail | 8040, slots 20 and 60 below the top, M8 T-nuts about 20 long | published, and used by [ebrake-bracket](../ebrake-bracket/) |
| T-slot depth | 11.5 drawn, 10.4 needed | not measured |
| Handbrake's holes | 35 × 86 | measured |
| Handbrake's plate thickness | 6 | guess |
| X52's base | about 170 × 170, two through-holes 150 × 150 apart in opposite corners | read off photos and a maker's drawing |
| Shifter plate, wheel upright, rail heights | see `dock_at`, `post_at`, `strut_run` | read off photos |

## Design choices

| Choice | Why |
|---|---|
| Straight down into a tapered, undercut pocket | One movement, no tools. The taper takes up play and the undercut holds against a pull on the handbrake. |
| Both units on the same foot profile | One dock on the rail, and nothing to unbolt. |
| Dock and handbrake foot print on their backs | All large loads then run along the layers. |
| Joystick foot prints upside down | The strips that the joystick stands on come out flat, with no supports. |
| Hook with five leaning steps | It finds the step that suits how deep the foot sits, and a foot that is pushed up draws it in. |
| Spring passes dead centre | It holds the lever both shut and open. |
| 8 under the rail bolts' washers | An M8×20 then reaches 10.4 into the slot. |
| Throttle posts' bolts deep in a thick block | An M8×20 is long enough there too. On top of the block it would take an M8×45. |
| Block fades into the stem | A step there tore first in the strength test. |
| Slits in the block | The slicer lays solid walls round them, which carry the bolt's pull past the 11% infill. |
| Foot's back window ends in an 18 mm bridge | With a point there, one load fell from 2.9 to 1.9 times. |

## Load estimate

FEA on the source design, PLA, with each part's own walls and infill. The number is how
many times the load the part takes in a typical print.

| Part and load | Takes | Target |
|---|---|---|
| Dock, 120 N pull on the handbrake | **2.15** | 2.5 |
| Handbrake foot, the same pull | 2.6 | 2.5 |
| Joystick foot, pushed or pulled hard | 2.5 to 3.8 | 2.5 |
| Joystick foot, leaned on at the front corner | 1.6 | 1.5 |
| Joystick foot, leaned on at the rear corner | 2.2 | 1.5 |
| Throttle post, grabbed and pulled | **1.9** | 2 |
| Throttle post, leaned on at a corner | 1.6 | 1.5 |
| Lever's hook | 5.4 | 2.5 |

The two in bold miss their target. A poor print could fail in the hard handbrake pull
itself. The leaning cases are rough and assume the X52's base is stiff. Creep, wear and
real impacts are not covered.
