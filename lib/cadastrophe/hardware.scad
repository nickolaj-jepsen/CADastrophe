//////////////////////////////////////////////////////////////////////
// LibFile: hardware.scad
//   Shared fastener, 8040 aluminum extrusion, and printer-bed constants
//   (all millimetres) for CADastrophe projects.
// Includes:
//   include <cadastrophe/hardware.scad>
//////////////////////////////////////////////////////////////////////

// --- FDM bolt clearance holes (mm) ---

// Constant: M3_CLEAR
// Synopsis: FDM clearance hole diameter for M3 fasteners (mm).
M3_CLEAR = 3.4;

// Constant: M4_CLEAR
// Synopsis: FDM clearance hole diameter for M4 fasteners (mm).
M4_CLEAR = 4.5;

// Constant: M5_CLEAR
// Synopsis: FDM clearance hole diameter for M5 fasteners (mm).
M5_CLEAR = 5.5;

// Constant: M6_CLEAR
// Synopsis: FDM clearance hole diameter for M6 fasteners (mm).
M6_CLEAR = 6.5;

// Constant: M8_CLEAR
// Synopsis: FDM clearance hole diameter for M8 fasteners (mm).
M8_CLEAR = 8.5;

// --- ISO 4762 socket-cap heads (mm) ---

// Constant: M4_HEAD_D
// Synopsis: ISO 4762 M4 socket-cap head outer diameter (mm).
M4_HEAD_D = 7.0;

// Constant: M5_HEAD_D
// Synopsis: ISO 4762 M5 socket-cap head outer diameter (mm).
M5_HEAD_D = 8.7;

// Constant: M5_HEAD_H
// Synopsis: ISO 4762 M5 socket-cap head height (mm).
M5_HEAD_H = 5.0;

// Constant: M8_HEAD_D
// Synopsis: ISO 4762 M8 socket-cap head outer diameter (mm).
M8_HEAD_D = 13.0;

// Constant: M8_HEAD_H
// Synopsis: ISO 4762 M8 socket-cap head height (mm).
M8_HEAD_H = 8.0;

// --- Hex nuts (mm) ---

// Constant: M4_NUT_W
// Synopsis: M4 hex nut width across flats (mm).
M4_NUT_W = 7.0;

// Constant: M4_NUT_T
// Synopsis: M4 hex nut thickness (mm).
M4_NUT_T = 3.2;

// Constant: M5_NUT_W
// Synopsis: M5 hex nut width across flats (mm).
M5_NUT_W = 8.0;

// Constant: M5_NUT_T
// Synopsis: M5 hex nut thickness (mm).
M5_NUT_T = 4.0;

// --- DIN 125 flat washers (mm) ---

// Constant: M5_WASHER_D
// Synopsis: DIN 125 M5 flat washer outer diameter (mm).
M5_WASHER_D = 10.0;

// Constant: M8_WASHER_D
// Synopsis: DIN 125 M8 flat washer outer diameter (mm).
M8_WASHER_D = 17.0;

// --- 40-series 8040 aluminum profile (mm) ---

// Constant: PROFILE_8040_W
// Synopsis: 8040 extrusion wide face width (mm).
PROFILE_8040_W = 80;

// Constant: PROFILE_8040_D
// Synopsis: 8040 extrusion narrow face width (mm).
PROFILE_8040_D = 40;

// Constant: PROFILE_SLOT_PITCH
// Synopsis: Center-to-center T-slot spacing on an 80 mm face (mm).
PROFILE_SLOT_PITCH = 40;

// Constant: PROFILE_SLOT_X
// Synopsis: T-slot offset from the center of an 80 mm face (mm).
PROFILE_SLOT_X = 20;

// Constant: TNUT_40_M8_LEN
// Synopsis: Typical 40-series M8 slide-in T-nut length along the slot (mm).
TNUT_40_M8_LEN = 20;

// --- Printer build volumes (mm) ---

// Constant: BED_BAMBU_A1
// Synopsis: Bambu Lab A1 build volume [W, D, H] in mm.
BED_BAMBU_A1 = [256, 256, 256];

// Module: assert_fits_bed()
// Synopsis: Asserts that a part envelope fits a printer bed (90-degree XY rotation allowed).
// Usage:
//   assert_fits_bed(size, [bed]);
// Arguments:
//   size = Part bounding-box vector [x, y, z] in mm.
//   bed = Build volume vector [w, d, h] in mm. Default: BED_BAMBU_A1
module assert_fits_bed(size, bed = BED_BAMBU_A1) {
    xy_ok = (min(size[0], size[1]) <= min(bed[0], bed[1]))
         && (max(size[0], size[1]) <= max(bed[0], bed[1]));
    assert(
        xy_ok && size[2] <= bed[2],
        str("part envelope ", size, " exceeds bed ", bed)
    );
}
