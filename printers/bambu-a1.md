# Bambu Lab A1

What to know about this printer before printing any part. What happened in each
print is in that project's `PRINTS.md`, such as
[uniflag-wing](../projects/uniflag-wing/PRINTS.md).

Checked with a 0.4 mm nozzle, the textured PEI plate and Bambu Studio 02.08.00.50.

Each point says where it comes from:

- **Files:** read from the A1's start G-code, Bambu's profiles, Studio's source code
  or a sliced file.
- **Print:** seen in a print here.
- **Read:** advice from Bambu or other owners, not tested here.

## Before each print

1. Read the part's earlier prints.
2. Run `scad slice <name> --part <part>` and open the project it saves in Studio.
   Check that the plate type says Textured PEI Plate, and do not auto-arrange.
3. Push the plate back against both rear stops. (Read)
4. Wash the plate with hot water and dish soap before a large flat part. Bambu
   names dust, grease and fingerprints as the most common cause of first-layer
   spaghetti. (Read)
5. Choose the brim in `project.toml`. Do not leave it to Studio.
6. Watch the first layer, and look at the corners again after a few layers.

## What `scad slice` checks

It slices with Bambu's own A1 profiles, the part's settings from `project.toml` and
the values in [bambu-a1.toml](bambu-a1.toml). Then it reads the first layer, brim
included, from the G-code. It saves no project if that layer runs off the bed or
into the purge line, and it warns about the rear right corner. It also counts the
brim lines on each side.

- It does not predict warping or how strong a part is.
- Its time can be a few minutes too long. Studio's command line limits the A1 to
  6000 mm/s² and its window does not. (Files) Three parts came out 4 seconds longer
  to 2 minutes shorter in the window, with the same first layer and brim.

## Where to put the part

**Keep the part and its brim off X 100–165, Y 0–7.** The A1 draws a purge line at
Y -0.5 in every print, and a second one at Y 1 when flow dynamics calibration is
on. The first 20 mm is a fat bead, 3–4 mm wide by calculation. Studio reserves no
space for it and gives no warning. (Files)

`scad slice` checks this. It centres the part on the bed; to move it, give the part
`print = { center = [128, 114] }` in `project.toml`. To make Studio refuse a part that you place there by
hand, set this up once:

1. Edit the printer preset "Bambu Lab A1 0.4 nozzle" and turn on Advanced.
2. Under Basic information > Printable space > Bed exclude area, enter
   `100x0,165x0,165x7,100x7`.
3. Save it as "A1 purge strip".
4. Set the plate type to Textured PEI Plate again. **Studio switches it to Cool Plate
   when you first select the preset**, and PLA then gets a 35 °C bed instead of 65 °C.
   It remembers your choice after that.

Studio then lists a part on the strip under "Outside" and does not let you slice its
plate. In a test, that stopped the uniflag-wing layout that failed and let the one
that worked through.

- It does not count the brim, so check that yourself in the preview.
- It fills in the hollows of a part's outline, so it also refuses a part that only
  reaches around the strip.
- The strip belongs to the start G-code dated 20260513. Check it again if Bambu
  changes that.

**Keep the part and its brim out of the rear right corner**, X 226–256, Y 224–256.
If they reach in there, even with an empty part of the bounding box, the A1 stops
checking the nozzle for blobs after layer 3. (Files)

## Brim

- **Auto gives a large flat part no brim.** It looks at how easily a part tips
  over, not at warping. (Files)
- **You get less than you type.** 2.5 mm becomes 4 lines, about 1.8 mm. (Files)
- **2.5 mm did not hold a corner** of a 253 × 211 mm PLA frame. (Print)
- Bambu suggests 8–10 mm where PLA corners lift, or brim ears on just those corners
  (brim type Painted). (Read) If a part also needs its normal brim, a one-layer tab
  at the corner should do the same. Not tried.

If a corner lifts, look at what came loose. When the plastic leaves the plate, it
needs a cleaner plate or more brim. When the steel plate leaves the magnetic bed
with the part still on it, neither will help. (Read)

## Settings for a large flat PLA part

One print used both sets below. It finished, but one corner still lifted. They were
changed together with the brim and the position, so none is proven on its own.

The values are in [bambu-a1.toml](bambu-a1.toml). A part asks for a set with
`settings = ["slow-first-layer"]` in `project.toml`, and `scad slice` prints the
stock value next to each one.

- **`slow-first-layer`:** lower speeds, and for PLA a 70 °C bed and the fan off for
  three layers. Slowing the first layer is also Bambu's advice.
- **`slow-later-layers`:** nothing shows that these help a low part, and they cost
  about 45 minutes of a 3-hour print. Try without them first. The print that failed
  also had the outer walls at 120 mm/s.

## Wide inner walls

`wide-inner-walls` prints the inner walls 0.65 mm wide instead of 0.45. Three walls are
then about as thick as four stock ones. The
[Stream Deck strut](../projects/stream-deck-mount/PRINTS.md) was printed with it and
works. (Print) Its strength was not compared.

## Sources

- [Bambu: warping](https://wiki.bambulab.com/en/filament-acc/filament/print-quality/warping-falling-off-collapsing)
- [Bambu: spaghetti](https://wiki.bambulab.com/en/filament-acc/filament/print-quality/spaghetti)
- [Bambu: cleaning the plate](https://wiki.bambulab.com/en/filament-acc/acc/pei-plate-clean-guide)
- [Bambu: nozzle blob check](https://wiki.bambulab.com/en/a1-mini/manual/nozzle-warp-detection)
- [A1 owner: the steel plate lifted, not the part](https://forum.bambulab.com/t/big-print-pla-warping-a1/147198)
