# bag-comb

A strip of six snap slots that zip-ties to a perforated steel panel and holds
big (50–80 l) bags ready to grab. Bunch one corner of a bag, drop it into the
V and push it toward the panel until it clicks into the round eye. The
shelf rises 12° toward you, so a hanging bag settles into its slot. Strips
mount side by side; two make a row of twelve.

**Parts:** `comb` (default) is the strip, `coupon` a flat three-throat grip
test, `assembly` the gallery view, and `collide` must render empty.

**Print the coupon first** (~28 g). Its throats are 2.6 / 3.3 / 4.0 mm, the
narrowest at the clipped corner. Set `neck` to the one that holds your bags
without tearing the film, then print the strips.

**Key params (mm):** `neck=4.0` (true throat gap, *the* grip knob) · `slots=6`
(2–7 fit the A1 bed) · `step=35` · `mouth=26.5` · `eye_d=7` · `tilt=12` ·
`tie_w=26` / `tie_dz=15` (tie windows).

**Hardware:** 2× zip tie 4.8 × 200 mm per strip.

**Mounting:** each tie goes through the upper window and a panel hole, down
behind the sheet, and back out through the hole below and the lower window.
If you can't reach behind the panel, bend the tie into a U first so its tip
comes back out. The windows are wide because the panel's **hole spacing is
unmeasured**: 14 mm is read off a photo. Spacings of 12–20 mm all mount with
10 mm holes, though the strip may need to slide sideways to find a column.
Leave the heads in front, and thread the ties before loading bags.

**Print:** as exported, shelf underside down, no supports. PLA, 0.2 mm
layers, 4 walls, 15 % infill: the plate and ribs are thin enough to be nearly
all wall, so more infill adds little. Use PETG only if the panel gets hot
(direct sun, a summer shed or van). The only ceilings are the four tie
windows, which bridge ~20 mm. Not yet printed.

Origin, changes from the source design and load estimates: [SPEC.md](SPEC.md).
