# magnet-puck

A small puck that hooks into one hole of a perforated steel panel and pinches
the corner of a big 50–80 l bag against the steel with two ring magnets. Press
the pad at the top with your thumb and the bottom swings open, like a
clothespin. That works with cold hands and gloves. Slide a flat, folded corner of
the bag up until it meets the hook, and let go. Yank the bag down to take it. Print one puck per bag. Each puck stands
alone, so there is no rail to mount.

This is a different take on [bag-comb](../bag-comb/), for places where a nudge
or some wind could shake bags out of a friction slot.

## Magnets

The slot fits two stacked neodymium rings, 17.5–18 mm wide and 2.5 mm thick, with
a 5 mm hole. No glue is needed: they press against a thin roof on the panel side, and a springy catch
keeps them from sliding out.

1. Snap two rings together, keeping your fingertips clear. If they push apart,
   turn one over. The stack should measure 4.9–5.1 mm. Otherwise set `mag_t` to
   half of what you measure.
2. Check that nothing hangs from the roof inside the slot, and that both slits in
   the front are open all the way through.
3. Hold the puck in your hand, not flat on a table, because the tongue between
   the slits bends out through the smooth front. Push the stack in from the side
   until the catch snaps back behind it.
4. Let the puck grab the panel through a scrap of bag and pull it off a few times.
   The magnets should stay in.

To get them out, push the catch towards the smooth front with a small screwdriver and
draw the stack out with something made of steel.

The roof keeps the magnets 0.4 mm off the bag, which costs a little over a
quarter of their pull. Set `magnets = 3` to win most of it back. Change `mag_d` and `mag_t`
for other sizes.

### Glued version

`hold = "glue"` (`magnet-puck-glued`) has an open pocket, so the magnets touch the
bag and hold harder.

1. Snap two rings together as above.
2. Roughen the back and rim of the stack with fine sandpaper and wipe it clean.
3. Glue the floor and the wall of the pocket, so both rings are held. The stack
   should stand about 0.2 mm proud of the plastic.
4. Let the glue cure fully. Then let the puck grab the panel through a scrap of
   bag and pull it off. Both rings should stay in the puck.

Keep finished pucks well apart, or they jump together. Keep loose magnets away
from small children, because swallowed magnets can cause serious injury.

## Mounting

Hold the puck a little off the panel with its bottom tipped well out, feed the
hook in and up, and let the bottom swing home. The magnets should land around the next hole straight down. The
14 mm hole spacing was read off a photo. If yours differs, set `reach` to the
distance between hole centres.

Pressing the pad flat opens the bottom about 7 mm and does not unhook the puck on
sheet of 1.5 mm or more with 10 mm holes. If your holes measure over 10.2 mm, set
`hole_d` to match. To take a puck down, press the pad, grab the bottom, and
swing it out past 10 mm. On 1 mm sheet it can come loose at about 7 mm, so press
gently there.

## Print

Print the puck as exported, with the smooth front on the bed and no supports.
Use PLA, 0.2 mm layers, 3 walls, and 15% infill. One puck takes about 3.5 g
and 20 minutes in PrusaSlicer at moderate speeds. The step behind the hook overhangs by up
to 61°, but it is only 7 mm wide, and a little droop there does no harm.

The slot's roof is an 18 mm bridge, two layers thick. A slicer may suggest supports
for it. Leave them off, because they would be stuck inside the slot.

A first glued puck without the press pad was printed and fitted the panel, but its
pocket was too tight for the magnets and its lip was too hard to lift in gloves.
The current shape has not been printed yet. Print one, slide its magnets in, and
yank a real bag from it before printing the rest. Pull one outward too, since
that is the weak direction.

For the origin, checks, and load estimates, see [SPEC.md](SPEC.md).
