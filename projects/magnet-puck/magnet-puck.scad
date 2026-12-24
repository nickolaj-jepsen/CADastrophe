// =====================================================================
//  Magnet puck — hooks into one hole of a perforated steel panel and
//  pinches the corner of a big (50-80 l) bag to the steel with glued-in
//  ring magnets. Yank the bag down to take it.
//
//  Film grips the puck as hard as it grips the steel, so without the hook
//  a pulled bag would take the puck along.
//
//  WALL frame (all geometry maths): the puck's back on y = 0, +Y = into
//    the panel, Z = up, origin at the centre of the hole it hooks into.
//  PRINT frame (what this file exports): smooth front on z = 0, hook up.
//    print = up(thick) xrot(90) wall, so print z = wall y + thick.
// =====================================================================
include <BOSL2/std.scad>
include <cadastrophe/fdm.scad>
include <cadastrophe/hardware.scad>
$fa = 2; $fs = 0.5;

part = "puck"; // [puck, assembly, collide]

/* [Magnets - rings, stacked and glued into an open pocket] */
magnets  = 2;      // per puck; two pull about twice as hard as one
mag_d    = 17;
mag_t    = 2;      // each
mag_bore = 5;      // ghost only
mag_fit  = 0.4;    // pocket diameter clearance
proud    = 0.2;    // the stack stands out of the plastic by this, so it touches the film

/* [Puck] */
width    = 22;     // round the magnet
neck_w   = 14;     // round the hook
skin     = 1.4;    // plastic in front of the magnets
reach    = 14;     // hook to magnet = one hole spacing, so the ring lands around the next hole down
lip      = 5;      // grip below the magnet: short, since an outward pull levers on it
lip_t    = 1.4;    // lip edge thickness
foot_ch  = 0.6;    // bed-edge chamfer: elephant-foot relief + soft front

/* [Panel - hook size, and the ghosts] */
hole_d   = 10;     // measured
mesh_p   = 14;     // hole spacing: read off a photo, NOT measured
sheet_t  = 2;      // guess

/* [Ghosts only] */
film_t   = 0.3;    // folded bag corner between magnet and steel
tip      = 0;      // lip lifted by this many degrees; 14 loads a bag
pucks    = 6;
bag_drop = 320;    // drawn length only; real bags hang ~800

// --- derived (mm) ---
lap      = CADA_LAP;
pocket_d = mag_d + mag_fit;
pocket_t = magnets * mag_t - proud;
thick    = pocket_t + skin;
hook_w   = 0.7 * hole_d;
hook_low = -0.26 * hole_d;   // clears the hole's back rim while the puck tips 14 degrees
neck_z   = -3;
lip_top  = -reach - pocket_d / 2 - 0.9;
lip_end  = -reach - lip - (width - 6) / 2;
gap      = proud + film_t;   // puck back to panel face, with a bag in

// Hook side view [y, z]. The step behind the sheet holds until the lip is
// lifted about 22 degrees (17 on 1 mm sheet, see SPEC.md). The slope at
// the root is there because an outward pull splits the layers in that corner.
hook_path = [[-1.5, hook_low], [4.6, hook_low], [7.8, hook_low + 3.2], [8.8, 7.2], [7.4, 8.4],
             [4.4, 4.6], [3.2, 2.4], [1.1, 2.4], [0, 3.5], [-1.5, 3.5]];
hook_top  = 8.4;

// Half height of the hole at the hook's flanks, and how far the puck sags
// until the hook rests on the rim.
rim  = sqrt((hole_d / 2)^2 - (hook_w / 2)^2);
sag  = rim + hook_low;
bite = hook_top - sag - rim; // hook tip above the hole's top rim, at rest

assert(magnets >= 1 && magnets == floor(magnets), "magnets must be a whole number");
assert(proud >= 0 && proud < mag_t / 2, "the outer magnet needs at least half its rim in the pocket");
assert(skin >= 1.2, "plastic in front of the magnets < 1.2 mm");
assert(thick >= 3 && lip_t < thick, "puck too thin for its lip and hook root");
assert((width - pocket_d) / 2 >= 1.6, "pocket wall < 1.6 mm: raise width");
assert(hook_low - (pocket_d / 2 - reach) >= 1.6, "pocket runs into the hook: raise reach");
assert(lip_end < lip_top - 2, "no room for the fingernail slope: raise lip");
assert(sag > 0, "hook does not fit the hole");
assert(bite >= 3, "hook barely catches the sheet: hole too large for this profile");
assert(sheet_t + gap <= 3.2, "sheet too thick for the step behind the hook");

echo(str("puck ", thick, " mm thick; pocket ", pocket_d, " x ", pocket_t, " mm for ",
         magnets, " magnet(s); hook bites ", bite, " mm behind the sheet"));

// ---------------------------------------------------------------------
// puck (wall frame)
// ---------------------------------------------------------------------
// Disc on the xz plane, front (-Y) rim chamfered.
module lobe(d, z) translate([0, 0, z]) xrot(90) cyl(d = d, h = thick, chamfer2 = foot_ch, anchor = BOTTOM);

module along_x(w) { rotate([90, 0, 90]) linear_extrude(w, center = true) children(); }

module puck() {
    difference() {
        union() {
            // A drop no bigger than the ring needs, to save plastic and time
            hull() { lobe(neck_w, neck_z); lobe(width, -reach); }
            hull() { lobe(width, -reach); lobe(width - 6, -reach - lip); }
        }
        // back leans away at the bottom for a fingernail...
        along_x(2 * width) polygon([[0, lip_top], [lip_t - thick, lip_end], [lip_t - thick, lip_end - lap],
                                    [lap, lip_end - lap], [lap, lip_top]]);
        // ...and at the top, so the puck can tip open
        along_x(2 * width) polygon([[0, 2], [-12, 14], [lap, 14], [lap, 2]]);
        // open pocket: 0.6 mm of plastic over a magnet this thin would cost half its pull
        translate([0, lap, -reach]) xrot(90) cyl(d = pocket_d, h = pocket_t + lap, anchor = BOTTOM);
    }
    along_x(hook_w) polygon(hook_path);
}

// ---------------------------------------------------------------------
// ghosts (wall frame): panel face on y = 0, holes staggered 60 degrees
// ---------------------------------------------------------------------
mesh_col = mesh_p * sqrt(3);

module panel(w, h) {
    nx = ceil(w / mesh_col / 2); nz = ceil(h / mesh_p / 2);
    color("#a9b0b6") translate([0, sheet_t, 0]) xrot(90) linear_extrude(sheet_t)
        difference() {
            rect([w, h], rounding = 4);
            for (i = [-nx : nx], j = [-nz : nz], o = [0, 0.5])
                translate([(i + o) * mesh_col, (j + o) * mesh_p]) circle(d = hole_d, $fn = 48);
        }
}

module magnet_stack()
    color("#cfd3d6") for (i = [0 : magnets - 1])
        translate([0, proud - i * mag_t, -reach]) xrot(90)
            tube(od = mag_d, id = mag_bore, h = mag_t, anchor = BOTTOM);

// Lifted by the lip: the puck turns about a line just above the hole's centre.
module tipped() translate([0, -gap, 2]) xrot(-tip) down(2) children();

// Flat folded corner under the magnet, then a rigid fluted drape.
module bag() {
    function ring(w, d, a, y, z) = [for (t = [0 : 6 : 354])
        [w / 2 * (1 + a * cos(5 * t)) * cos(t), y + d / 2 * (1 + a * cos(5 * t)) * sin(t), z]];
    f = film_t;
    color("#d9ecf7", 0.55) skin([
        ring(28, 52, 0.14, -32, -bag_drop), ring(27, 50, 0.1, -31, -bag_drop * 0.6),
        ring(24, 32, 0.1, -20, -bag_drop * 0.25), ring(18, f, 0, -f / 2, lip_end - 4),
        ring(18, f, 0, -f / 2, -5)], slices = 6);
}

if (part == "puck") up(thick) xrot(90) puck();
else if (part == "collide") {
    // must render EMPTY: puck vs panel and magnets, at rest and while tipping.
    // Slack of 0.05 keeps resting contact from registering as a sheet.
    intersection() {
        tipped() puck();
        union() {
            panel(4 * mesh_col, 6 * mesh_p);
            tipped() translate([0, 0.05, 0]) magnet_stack();
        }
    }
}
else if (part == "assembly") {
    panel((pucks + 1) * 1.5 * mesh_col, 14 * mesh_p);
    for (i = [0 : pucks - 1])
        translate([(i - floor(pucks / 2)) * 1.5 * mesh_col, 0, (i - floor(pucks / 2)) % 2 == 0 ? 0 : mesh_p / 2]) {
            tipped() { color("#f5b700") puck(); magnet_stack(); }
            if (i != 1) bag(); // one pulled off
        }
}
else assert(false, str("unknown part: ", part));
