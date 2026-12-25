// =====================================================================
//  Magnet puck — hooks into one hole of a perforated steel panel and
//  pinches the corner of a big (50-80 l) bag to the steel with ring
//  magnets. Yank the bag down to take it.
//
//  The magnets slide in from the side, past a springy catch and under a thin
//  roof that they press against, so nothing is glued. hold = "glue" is the
//  open pocket instead: more grip, but the magnets pull at the glue.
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

part = "puck"; // [puck, assembly, collide, insert]
hold = "slot"; // [slot, glue]

/* [Magnets - rings, stacked] */
magnets  = 2;      // per puck; two pull about twice as hard as one
mag_d    = 17.8;   // measured 17.5-18
mag_t    = 2.5;    // each: two measure 5
mag_bore = 5;      // ghost only
mag_fit  = 0.4;    // pocket diameter clearance

/* [Slot] */
roof     = 0.4;    // plastic between magnet and film, 2 layers: every 0.2 mm costs about 15% of the pull
play     = 0.4;    // slot height clearance; leaves room for the bridged roof to sag
grab     = 0.6;    // the catch stands this far in the stack's way
tongue_w = 8;
tongue_l = 11;     // root to catch; shorter is stiffer and strains the plastic more
slit     = 1;

/* [Glue] */
proud    = 0.2;    // the stack stands out of the plastic by this, so it touches the film

/* [Puck] */
width    = 22.5;   // round the magnet
skin     = 1.4;    // plastic in front of the magnets
reach    = 14;     // hook to magnet = one hole spacing, so the ring lands around the next hole down
lip      = 5;      // grip below the magnet: short, since an outward pull levers on it
lip_t    = 1.4;    // lip edge thickness

/* [Press pad: push it and the lip swings open, gloves on] */
press    = 16;     // degrees until the pad lies flat on the panel; must stay under the unhooking angle
pad_w    = 16;
pad_t    = 2;      // at the tip

/* [Finish] */
foot_ch  = 0.6;    // bed-edge chamfer: elephant-foot relief + soft front

/* [Panel - hook size, and the ghosts] */
hole_d   = 10;     // measured; sizes the hook
panel_d  = 10;     // the ghost panel's holes: vary this to try the same hook in other holes
mesh_p   = 14;     // hole spacing: read off a photo, NOT measured
sheet_t  = 2;      // guess

/* [Ghosts only] */
film_t   = 0.3;    // folded bag corner between magnet and steel
tip      = 0;      // rocked open by this many degrees; 14 loads a bag
pucks    = 6;
bag_drop = 320;    // drawn length only; real bags hang ~800

// --- derived (mm) ---
lap      = CADA_LAP;
pocket_d = mag_d + mag_fit;
slotted  = hold == "slot";
pocket_t = magnets * mag_t + (slotted ? play : -proud);
cover    = slotted ? roof : 0;
thick    = skin + pocket_t + cover;
mag_y    = slotted ? -roof : proud;  // outer face of the stack, seated
hook_y   = slotted ? -proud : 0;     // so the hook meets the sheet alike in both versions
mouth    = width / 2;                // the slot opens towards +x
strain   = 1.5 * skin * grab / tongue_l^2;
hook_w   = 0.7 * hole_d;
hook_low = -0.26 * hole_d;   // clears the hole's back rim while the puck rocks open
pad_top  = (thick - pad_t) / tan(press);
lip_top  = -reach - pocket_d / 2 - (slotted ? 2 : 0.9); // the roof's strands need wall to land on
lip_end  = -reach - lip - (width - 6) / 2;
gap      = max(mag_y, 0) + film_t;   // puck back to panel face, with a bag in

// Hook side view [y, z]. The step behind the sheet holds until the lip is
// lifted about 21 degrees (15 on 1 mm sheet, see SPEC.md). The slope at
// the root is there because an outward pull splits the layers in that corner.
hook_path = [[-1.5, hook_low], [2.4, hook_low], [7.8, hook_low + 3.4], [8.8, 7.2], [7.4, 8.4],
             [4.4, 4.6], [3.2, 2.4], [1.1, 2.4], [0, 3.5], [-1.5, 3.5]];
hook_top  = 8.4;

// Half height of the hole at the hook's flanks, and how far the puck sags
// until the hook rests on the rim.
rim  = sqrt((hole_d / 2)^2 - (hook_w / 2)^2);
sag  = rim + hook_low;
bite = hook_top - sag - rim; // hook tip above the hole's top rim, at rest

assert(magnets >= 1 && magnets == floor(magnets), "magnets must be a whole number");
assert(slotted || hold == "glue", str("unknown hold: ", hold));
assert(!slotted || roof >= 0.4, "roof needs two layers");
assert(!slotted || play >= 0.2, "no room for the bridged roof to sag");
assert(!slotted || grab >= 0.5, "a rounded magnet edge would slip past the catch");
assert(!slotted || strain <= 0.015, "tongue bends too far for PLA: lengthen it or reduce grab");
assert(!slotted || mouth - pocket_d / 2 >= 2, "no room for the catch: raise width");
assert(!slotted || pocket_d - tongue_w - 2 * slit >= 4, "tongue leaves too little floor under the magnets");
assert(proud >= 0 && proud < mag_t / 2, "the outer magnet needs at least half its rim in the pocket");
assert(skin >= 1.2, "plastic in front of the magnets < 1.2 mm");
assert(thick >= 3 && lip_t < thick, "puck too thin for its lip and hook root");
assert((width - pocket_d) / 2 >= 1.6, "pocket wall < 1.6 mm: raise width");
assert(hook_low - (pocket_d / 2 - reach) >= 1.6, "pocket runs into the hook: raise reach");
assert(thick - pad_t >= 2, "puck too thin to rock");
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
module lobe(d, z, x = 0) translate([x, 0, z]) xrot(90) cyl(d = d, h = thick, chamfer2 = foot_ch, anchor = BOTTOM);

// The slot needs square shoulders, so that both ends of the roof's open edge land on wall.
module middle() {
    lobe(width, -reach);
    if (slotted) for (s = [-1, 1]) lobe(3, -reach + s * (width - 3) / 2, mouth - 1.5);
}

module along_x(w) { rotate([90, 0, 90]) linear_extrude(w, center = true) children(); }

// Solid between y0 and y1 from an [x, z] outline measured from the magnet's centre.
module across_y(y0, y1) translate([0, y1, -reach]) xrot(90) linear_extrude(y1 - y0) children();

module slot(flex = 0) {
    floor_y = -cover - pocket_t;
    difference() {
        across_y(floor_y, -cover) hull() { circle(d = pocket_d); right(mouth) rect([2 * lap, pocket_d]); }
        // Catch: a ramp for the way in, square to the magnets' rim on the way out.
        // flex is how far the tongue is bent aside.
        difference() {
            h = play + grab - flex;
            translate([0, 0, -reach]) linear_extrude(tongue_w - 0.4, center = true)
                polygon([[mouth - 4, floor_y - lap], [mouth - 0.1 + lap / h, floor_y - lap],
                         [mouth - 1.1, floor_y + h], [mouth - 4, floor_y + h]]);
            across_y(floor_y - 2 * lap, 0) circle(d = pocket_d);
        }
    }
    // the roof stops just past the magnets
    across_y(-cover - lap, lap) translate([pocket_d / 2 + 0.5, -pocket_d / 2 - CADA_EPS]) square([mouth, pocket_d + 2 * CADA_EPS]);
    // two slits free a tongue in the front skin
    for (s = [-1, 1]) across_y(-thick - lap, floor_y + lap)
        translate([pocket_d / 2 - tongue_l, s * (tongue_w + slit) / 2])
            hull() { circle(d = slit); right(tongue_l + mouth - pocket_d / 2 + lap) circle(d = slit); }
}

module puck(flex = 0) {
    difference() {
        union() {
            hull() { lobe(pad_w, pad_top - pad_w / 2); middle(); }
            hull() { middle(); lobe(width - 6, -reach - lip); }
        }
        // back leans away at the bottom for a fingernail...
        along_x(2 * width) polygon([[0, lip_top], [lip_t - thick, lip_end], [lip_t - thick, lip_end - lap],
                                    [lap, lip_end - lap], [lap, lip_top]]);
        // ...and behind the pad, so pressing it rocks the puck open
        along_x(2 * width) polygon([[0, 0], [pad_t - thick, pad_top], [pad_t - thick, pad_top + lap],
                                    [lap, pad_top + lap], [lap, 0]]);
        if (slotted) slot(flex);
        else across_y(-pocket_t, lap) circle(d = pocket_d);
    }
    translate([0, hook_y, 0]) along_x(hook_w) polygon(hook_path);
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
                translate([(i + o) * mesh_col, (j + o) * mesh_p]) circle(d = panel_d, $fn = 48);
        }
}

module magnet_stack()
    color("#cfd3d6") for (i = [0 : magnets - 1])
        translate([0, mag_y - i * mag_t, -reach]) xrot(90)
            tube(od = mag_d, id = mag_bore, h = mag_t, anchor = BOTTOM);

// Rocked open by the pad. The puck hangs low in its hole and climbs as it opens;
// this path clears 1-2.7 mm sheet, and 9.7-10.5 mm holes up to 14 degrees (SPEC.md).
module tipped() translate([0, tip > 0 ? -0.65 - hook_y : -gap, tip > 0 ? 0.021 * tip - 0.54 + (hook_y + proud) * sin(tip) : 0]) xrot(-tip) children();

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
            tipped() translate([0, slotted ? -0.05 : 0.05, 0]) magnet_stack();
        }
    }
}
else if (part == "insert") {
    // must render EMPTY: the stack slides in with the catch pressed aside
    intersection() {
        puck(flex = grab + 0.05);
        translate([0, -0.02, 0]) hull() { magnet_stack(); right(2 * mag_d) magnet_stack(); }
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
