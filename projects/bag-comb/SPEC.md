# Bag comb — design spec

Ported from a Claude 3D Builds design ("Slot comb for big bags"). All units
millimetres. Status: **modelled, geometry-verified, not printed**.

## Frames

- **Print frame** (what is exported): shelf underside on z = 0, −Y toward the
  user, back plate leaning `tilt` over the shelf.
- **Wall frame**: panel face on y = 0, Z up. `xrot(tilt)` takes wall to print.

Shelf-down is the only support-free orientation that lays layers along the
fingers. Its cost is that the plate/shelf corner is pulled across the layers,
which is why the ribs have a curved foot and the corner has a cove.

## Interfaces

| Feature | Value | Source |
|---|---|---|
| Panel hole diameter | 10 | given in the source design |
| Panel hole spacing | 14, staggered 60° | **read off a photo**; 12–20 supported |
| Sheet thickness | 2 | guess; only the ghost uses it |
| Bunched bag corner | ⌀4.4 | guess; the coupon settles it |

## Changes from the source design

| Change | Why |
|---|---|
| `neck` is the true gap, 4.0 | The source's "narrowest gap" was 2.6, but its corner rounding opened the built throat to 4.0. The port keeps the built shape and makes the number honest. `mouth` had the same problem (24 stated, ~26.7 built). |
| Half ribs on the end fingers | They had none, and were the weakest spot (below). Two neighbouring strips add up to one full rib. |
| 45° shoulders on the tie windows | Shortens the bridge from ~22–26 to ~20. The windows moved from 14 to 15 apart to keep the web between them as strong as before. |
| 3 mm cove at the plate/shelf corner | That corner is pulled across the layers. |
| Chamfer on the panel-side bed edge | First-layer squish there would hold the strip off the panel. |
| Tie windows follow `slots` | They were fixed for six slots. |
| Grip coupon | The grip depends on the bags, and no calculation settles it. |

Everything else matches: a boolean diff against the source's solid shows only
the changes above plus edge rounding, and the slot profile agrees to 0.2 mm.

## Load estimate

5 kg straight down on one fingertip, far more than an empty bag weighs but
plausible for someone yanking one. PETG, E = 3000 MPa, 1 mm voxel FEA, held at
both ties and pivoting on the bottom edge. Same model for both designs:

| Peak stress across layers (MPa) / tip sag (mm) | Source | This |
|---|---|---|
| Middle finger | 2.60 / 0.44 | 2.57 / 0.44 |
| End finger | 9.80 / 2.11 | **5.67 / 1.20** |

The source design allowed 10 MPa across layers, and its own 3.2× safety factor
was for the middle finger only. By that allowable the end finger is now at
about 1.8×. These are estimates for solid plastic: infill, creep, shock and the
ties themselves are not covered, and in-plane stress is higher locally around
the tie windows (16 MPa in the end-finger case).
