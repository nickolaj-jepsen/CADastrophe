# uniflag-wing

A two-part mount for a Pimoroni Cosmic Unicorn running
[uniflag](https://github.com/nickolaj-jepsen/uniflag) as a SimHub virtual flag.
It bolts to the outboard face of the right wheel-deck upright on an 8040 rig
and angles the 32×32 LED screen 25° toward the seat. It is meant to replace
[uniflag](../uniflag/), with buttons you can reach, a hidden cable and fewer
screws.

**Printed once, and good enough to use.** One corner of the front lifted from the
plate; see [PRINTS.md](PRINTS.md). The strength is still only estimated.

## Parts

- **Front:** the bezel and the wing beside it, in one piece.
- **Arm:** bolts to the rail, closes the back of the wing and carries the panel.
- **Fit test:** a small piece of both, with the joint, the lower spring and its
  stops. It takes about 16 g of filament.

## Hardware

- 3× M8×14 socket head bolts with washers and T-nuts
- 2× M5×14 socket head bolts with nuts and washers (1 mm thick, 10 mm wide)
- 1 cable tie, up to 4 mm wide

## Assembly

1. Push the two M5 nuts into the slots in the back of the front, past the small
   bumps that keep them in.
2. Lay the front face down. Slide the board's button edge under the hook on the
   outboard side, then lower the rest of it into place.
3. Hook the arm's tip onto the tooth at the lower outboard corner, swing the arm
   shut against the wing, and fasten it with the two M5 bolts. Put a washer under
   each head: without it, the bolt can push a bump out of the front face.
4. Put three T-nuts in the rail: two in the rear slot and one in the front slot.
   Start the upper rear bolt with its washer, only a few turns, so there is more
   than 7.6 mm between the washer and the rail.
5. Hang the arm on that bolt through the keyhole and let it drop 16 mm. **Hold
   on to it until the bolt is tight:** a loose T-nut slides down the slot.
6. Add the lower rear bolt and the front bolt, then tighten all three. Every
   bolt can be reached from behind with a straight hex key.
7. Plug in the USB cable, let it bend back along the rail, and tie it to the rib
   on the arm.

There is room for a plug up to 40 mm long, 11 mm thick and 14 mm wide. With a
35 mm plug the cable can bend at a 25 mm radius.

## Print

Both parts are exported in their print pose and need no supports. The front lies
face down and the arm stands on its flat brace. Each one fills most of a 256 mm
bed, so plan for one part per plate.

On a Bambu Lab A1, run `scad slice uniflag-wing --part front` (or `arm`, or
`fit-test`) and print the Studio project it saves. It has the settings and the
position below.

Use the same settings for every part: PLA, 0.2 mm layers, 4 walls and 15% gyroid
infill. Add a 5 mm brim to the arm and the fit test.

Give the front a 2.5 mm brim inside and outside; the bed has no room for more at
the sides. Keep it turned as exported, with its long side along X, and centre it at
Y 114. Do not auto-arrange it: with the long side along Y, it ends right beside the
A1's purge line. Slow it down as described on the [A1 page](../../printers/bambu-a1.md).

The front printed this way is good enough to use, but its front right corner on the
plate still lifted. Next time, wash the plate and add a 0.2 mm high tab at that
corner with Add part > Cube. It can reach 8 mm out in front of the corner and 10 mm
into the window. Use the stock A1 preset for this, because "A1 purge strip" refuses
the tab in front. None of this has been printed.

Use PETG if the rig stands in direct sun or a hot room, because PLA softens at
around 55 °C. PLA also gives a little under a bolt head, so tighten gently and
check the bolts again after a few days.

Before you print, start an M8×14 in a T-nut in the rail and check that it still
holds with only 4 mm of thread past the rail face. The keyhole needs that.

Print the fit test first. The tooth should slide into its slot without force,
and the springs should flex without cracking. If the tooth is tight, raise
`tooth_gap`.

The reasons behind the design are in [SPEC.md](SPEC.md).
