# magnet-puck

A small puck that hooks into one hole of a perforated steel panel and pinches
the corner of a big 50–80 l bag against the steel with two ring magnets. Lift
the lip about 5 mm, slide a flat, folded corner up until it meets the hook, and
let go. Yank the bag down to take it. Print one puck per bag. Each puck stands
alone, so there is no rail to mount.

This is a different take on [bag-comb](../bag-comb/), for places where a nudge
or some wind could shake bags out of a friction slot.

## Magnets

The pocket fits two stacked 17 × 2 mm neodymium rings with a 5 mm hole. Set
`magnets = 1` for a thinner puck with roughly half the grip, or change `mag_d`
and `mag_t` for other sizes.

1. Snap two rings together, keeping your fingertips clear. If they push apart,
   turn one over.
2. Roughen the back and rim of the stack with fine sandpaper and wipe it clean.
3. Glue the floor and the wall of the pocket, so both rings are held. The stack
   should stand about 0.2 mm proud of the plastic.
4. Let the glue cure fully. Then let the puck grab the panel through a scrap of
   bag and pull it off. Both rings should stay in the puck.

Keep finished pucks well apart, or they jump together. Keep loose magnets away
from small children, because swallowed magnets can cause serious injury.

## Mounting

Tip the lip well away from the panel, feed the hook in and up, and let the lip
swing home. The magnets should land around the next hole straight down. The
14 mm hole spacing was read off a photo. If yours differs, set `reach` to the
distance between hole centres.

Lifting the lip about 10 mm unhooks the puck, or less on thin sheet.

## Print

Print the puck as exported, with the smooth front on the bed and no supports.
Use PLA, 0.2 mm layers, 3 walls, and 15% infill. One puck takes about 2 g and
10 minutes with a generic fast profile. The step behind the hook overhangs by up
to 61°, but it is only 7 mm wide, and a little droop there does no harm.

This design has not been test-printed yet. Print one, glue its magnets in, and
yank a real bag from it before printing the rest. Pull one outward too, since
that is the weak direction.

For the origin, checks, and load estimates, see [SPEC.md](SPEC.md).
