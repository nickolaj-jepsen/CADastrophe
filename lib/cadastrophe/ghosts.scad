//////////////////////////////////////////////////////////////////////
// LibFile: ghosts.scad
//   Stand-in hardware for `render_only` assembly views: 8040 extrusion,
//   socket-head bolts, nuts, washers, and T-nuts. Drawn to look right,
//   not to cut against: take clearances from hardware.scad.
//   Nothing here sets a colour, so give each top-level statement of an
//   assembly one color(): the 3D view then keeps the solids separate.
// Includes:
//   include <BOSL2/std.scad>
//   include <cadastrophe/ghosts.scad>
//////////////////////////////////////////////////////////////////////
include <cadastrophe/hardware.scad>

// Constant: GHOST_ALU
// Synopsis: Anodised aluminium colour for profiles and sheet.
GHOST_ALU = "#a9b0b6";

// Constant: GHOST_STEEL
// Synopsis: Zinc-plated steel colour for fasteners.
GHOST_STEEL = "#cfd3d6";

// Constant: GHOST_BLACK
// Synopsis: Black plastic, still visible on the gallery's dark background.
GHOST_BLACK = "#43474c";

// [d, head d, head h, hex key, nut across flats, nut t, washer d, washer t]
_GHOST_SIZES = [
    [4, M4_HEAD_D, 4, 3, M4_NUT_W, M4_NUT_T, 9, 0.8],
    [5, M5_HEAD_D, M5_HEAD_H, 4, M5_NUT_W, M5_NUT_T, M5_WASHER_D, 1],
    [8, M8_HEAD_D, M8_HEAD_H, 6, 13, 6.5, M8_WASHER_D, 1.6],
];

function _ghost_size(d) =
    let (row = [for (s = _GHOST_SIZES) if (s[0] == d) s])
    assert(len(row) == 1, str("no ghost hardware for M", d))
    row[0];

// Module: ghost_8040()
// Synopsis: Length of 8040 extrusion along Z, centred, wide faces towards +/-Y.
// Usage:
//   ghost_8040(l);
// Arguments:
//   l = Length (mm).
module ghost_8040(l) {
    // slot profile, opening at y = 0 and running towards -y
    module slot() polygon([[-4.1, 1], [-4.1, -4.5], [-10, -4.5], [-10, -7.2], [-5, -12.2],
                           [5, -12.2], [10, -7.2], [10, -4.5], [4.1, -4.5], [4.1, 1]]);
    linear_extrude(l, center = true) difference() {
        rect([PROFILE_8040_W, PROFILE_8040_D], rounding = 3);
        for (r = [0, 180]) rotate(r) {
            for (s = [-1, 1]) translate([s * PROFILE_SLOT_X, PROFILE_8040_D / 2]) slot();
            translate([PROFILE_8040_W / 2, 0]) rotate(-90) slot();
            translate([PROFILE_SLOT_X, 0]) circle(d = 6.8);
        }
        rect([15, 28], rounding = 2);
    }
}

// Module: ghost_bolt()
// Synopsis: ISO 4762 socket-head bolt: head seat on z=0, shank towards -Z.
// Usage:
//   ghost_bolt(d, l);
// Arguments:
//   d = Thread size: 4, 5, or 8.
//   l = Shank length (mm).
module ghost_bolt(d, l) {
    s = _ghost_size(d);
    difference() {
        union() {
            cyl(d = s[1], h = s[2], chamfer2 = d / 12, anchor = BOTTOM);
            up(0.01) cyl(d = d, h = l + 0.01, chamfer1 = d / 10, anchor = TOP);
        }
        up(s[2] - d / 2) linear_extrude(d) hexagon(id = s[3]);
    }
}

// Module: ghost_nut()
// Synopsis: Hex nut on z=0, towards +Z.
// Usage:
//   ghost_nut(d);
// Arguments:
//   d = Thread size: 4, 5, or 8.
module ghost_nut(d) {
    s = _ghost_size(d);
    difference() {
        linear_extrude(s[5]) hexagon(id = s[4]);
        cyl(d = d, h = 3 * s[5]); // same facets as the bolt, or the union leaves slivers
    }
}

// Module: ghost_washer()
// Synopsis: DIN 125 washer on z=0, towards +Z.
// Usage:
//   ghost_washer(d);
// Arguments:
//   d = Thread size: 4, 5, or 8.
module ghost_washer(d) {
    s = _ghost_size(d);
    linear_extrude(s[7]) difference() { circle(d = s[6]); circle(d = d + 0.3); }
}

// Module: ghost_tnut()
// Synopsis: M8 slide-in T-nut for ghost_8040(), along X: z=0 is the profile's face.
// Usage:
//   ghost_tnut();
module ghost_tnut() {
    difference() {
        union() {
            down(4.6) cuboid([TNUT_40_M8_LEN, 15, 5], anchor = TOP);
            down(0.5) cuboid([TNUT_40_M8_LEN, 7.8, 5], anchor = TOP);
        }
        cyl(d = 8, h = 40);
    }
}
