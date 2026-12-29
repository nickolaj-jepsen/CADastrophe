# stream-deck-mount

A one-piece strut that holds an Elgato Stream Deck Mk1 upright beside the wheel of a
GT Omega PRIME Lite. It bolts to the seat-side slot of the right wheel-deck upright,
on the other side of it from [uniflag-wing](../uniflag-wing/), and puts the middle of
the deck 16 cm in front of the upright, above the hand that pulls the handbrake.

It is made for key presses and knocks, not for leaning on.

**Printed once, and it works well,** except that the USB cable didn't quite fit its
groove. The groove has been widened since, and that version has not been printed. See
[PRINTS.md](PRINTS.md). The strength is still only estimated.

## Hardware

- 2× M8×14 socket head bolts with washers and T-nuts

## Assembly

1. Clear the brim out of the cable groove and the slit behind the spring lip.
2. Take the end cap off the upright.
3. Start both T-nuts on the bolts, only a few turns, with a washer under each head.
4. Slide the strut down into the slot from the top.
5. Tighten both bolts with a straight hex key, to about 3 Nm. Stop if the plastic
   starts to dent.
6. Slide the deck in from above, with its cable on the outboard side, until the
   small catch clicks over its top corner.
7. Lead the cable down behind the wing and into the groove under the strut, and press
   it past the three clips. It comes out beside the upright.

To take the deck out, pull the finger tab towards you and lift.

## Fit

Print the `fit-test` part first. It is the lowest 18 mm of the tray and takes 40
minutes. The deck should slide in without play and without force. If it doesn't,
change `deck_thick` and `deck_thin`, the thickness at the logo edge and at the
opposite edge. The deck's lip makes them hard to measure, so trust the test.

The groove is `cable_play` wider than `cable`, and only its clips are narrower, by
`clip_bite`. Measure your cable before printing. As drawn, there is
room for a 3.5 mm one too, but the clips would hold it tightly.

`reach`, `inboard`, `height`, `yaw` and `tilt` place the deck. Hold a piece of
cardboard there before you print another pose.

## Print

It is exported standing, as it prints, and needs no supports. Use PLA, 0.2 mm layers,
3 walls with 0.65 mm wide inner lines, 15% infill and an 8 mm brim. On a Bambu Lab A1,
run `scad slice stream-deck-mount` and print the Studio project it saves. That takes
just under 5 hours and 191 g.

The reasons behind the design are in [SPEC.md](SPEC.md).
