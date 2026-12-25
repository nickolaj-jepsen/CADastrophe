# uniflag

A three-part mount for a Pimoroni Cosmic Unicorn running
[uniflag](https://github.com/nickolaj-jepsen/uniflag) as a SimHub virtual flag.
It bolts to the outboard face of the right wheel-deck upright on a GT Omega
PRIME Lite 8040 rig and angles the 32×32 LED screen 25° toward the seat. Each
part is a separate download, and a combined file holds all three.

## Parts

- **Bracket:** bolts to the 8040 rail and carries the leaning wall.
- **Frame:** the rear housing the board drops into, extended into a flat M5
  flange.
- **Ring:** the front clamp ring, with a sensor window in the left lip.

## Assembly

Follow this order so every fastener stays reachable:

1. Bolt the bracket to the rail with four M8×14 socket head bolts and T-nuts,
   slide it to height, and tighten it down.
2. Drop all five M4 hex nuts into the back pockets of the frame before mounting
   the frame, because the bracket wall blocks the bottom-left pocket once it is
   attached.
3. Mount the frame to the bracket wall with four M5×30 socket head bolts,
   washers, and nuts. Put the socket heads in the front counterbores and the
   washers and nuts behind the wall, before the board goes in, since the clamp
   ring covers the counterbore mouths.
4. Set the Cosmic Unicorn into the frame.
5. Fit the front clamp ring and fasten it with five M4×14 bolts from the front.
6. Zip-tie the USB cable through the wall-foot slots below the plug tunnel.

## Print

A 256 mm bed takes one part at a time, so plan for three plates. Every file is
exported in its print pose: the bracket sits rail-face down (its 25° wall
self-supports and the M5 bores are teardropped), the frame sits back-face down
with the notches open upward, and the ring sits front-face down. The combined
file is 604 mm wide, so let your slicer arrange its three bodies.

Print in PETG on an open-frame printer such as the Bambu A1, because ASA warps
at this footprint. Use 0.2 mm layers, at least 4 walls, 40–50% infill, and no
supports. The only bridges are short spans over the nut-pocket floors and
zip-tie slot ceilings. Add a 5 mm brim on the frame and ring and print on a
textured PEI sheet to keep the corners down; the bracket already has large
rounded corners and an elephant-foot chamfer for warp relief.

Design rationale and DXF-exact board dimensions are in [SPEC.md](SPEC.md) and
[docs/](docs/).
