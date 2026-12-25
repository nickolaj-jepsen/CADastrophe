# ebrake-bracket

A gusseted L-bracket that mounts a generic USB hall-effect handbrake
([bought as "Laroal 64 Bit"](https://www.amazon.de/-/en/dp/B0F17VZ6LT),
canonically an [ODDOR handbrake](https://www.aliexpress.com/store/1103335664))
to the inner vertical face of a GT Omega PRIME Lite 8040 side rail. The
handbrake sits upright on the shelf so the lever pulls straight back toward the
seat, with the shelf top flush with the profile top. The bracket is symmetric
in Y, so you can mount it on either side of the rig.

## Revision 2

This is revision 2, which has been test-printed. Revision 1 was printed and
test-fitted first, confirming both hole patterns and
keeping `leg_h = 75`. Its upper rail bolts at y = ±44 mm sat directly behind
the handbrake's corner nuts, so you could not reach them with the handbrake in
place.

Revision 2 moves the upper rail bolts inward to y = ±13 mm, between the
gussets. Because the T-nuts slide in the rail, any Y spacing works. The lower
pair stays wide at ±44 mm, and you can now install or remove either the
handbrake or the bracket without taking the other off. This revision also adds
an r5 cove fillet along the leg-to-shelf junction, 15 mm spot-faced bolt seats,
concave-arc gussets, teardropped plate holes, an elephant-foot chamfer with
bore countersinks on the bed face, and rounded corners. The envelope stays at
72 × 116 × 75 mm, at about 120 cm³ (down from 124 cm³ in revision 1).

## Assembly

Use four M8 bolts with nuts underneath for the handbrake baseplate, and four
M8×16 socket head bolts with T-nuts for the rail.

- Reach the upper rail bolts with a long ball-end 6 mm key, or a 1/4″ 6 mm bit
  socket with at least a 100 mm extension, straight along the channel between
  the gussets from beyond the shelf edge.
- Seat the upper rail bolts as bare socket heads in the spot-faces, because
  washers do not fit under the shelf. The two upper T-nuts sit 26 mm apart in
  one rail slot, leaving about 6 mm of slack between 20 mm nuts.
- Tighten the handbrake nuts from above with a bolt driver while holding each
  nut from the side with an open-end wrench. A socket coming straight up from
  below hits the lower rail-bolt heads on the rear pair.
- Route the USB cable outboard of the gussets so it stays clear of the center
  channel you need for the upper rail bolts.
- With PETG, torque the M8 bolts to 3–4 N·m and re-torque them after a day,
  since PETG creeps under clamping load. ASA holds torque without creeping.

## Print

Print as exported, with the rail face on the bed, for both a fit-check and the
final part.
This orientation needs no supports, and layers stack inboard along X so the
pull force (−Y) and part weight (−Z) load every layer in-plane rather than
across the layer bond. The only ceilings are the 8 mm-deep window rims and
about 2 mm teardrop caps. Bed contact is roughly 70 cm², so you do not need a
brim.

For a quick fit-check, use 0.28 mm layers and 15% gyroid infill. For the
load-bearing part, use PETG or ASA, at least 4 walls, and 40–50% infill. Add
about 0.1 mm of X-Y hole compensation if your M8 bolts bind; the bed-side bore
countersinks already absorb first-layer squish.

Measured interfaces, the coordinate frame, revision 1 to 2 changes, and
verified clearances are in [SPEC.md](SPEC.md).
