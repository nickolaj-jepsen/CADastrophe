// =====================================================================
//  Stream Deck mount: a one-piece front strut that holds a Stream Deck Mk1
//  upright beside the wheel of a GT Omega PRIME Lite. It bolts to the slot
//  that faces the driver, and reaches forward over the handbrake hand.
//
//  DECK frame (all geometry maths): the deck's face on y = 0 looking to -Y,
//    +X from its thin edge to its logo edge, Z up along the 118 side.
//  RIG frame [a, b, c]: a outward from the upright's inner face, b away
//    from the driver from its front face, c up from its top end.
//  PRINT frame (what this file exports): the deck frame turned 90 degrees
//    about Z, with the sole on z = 0. The tray prints standing, so every
//    layer holds the lips, the spring leaf and the slit behind it.
// =====================================================================
include <BOSL2/std.scad>
include <BOSL2/beziers.scad>
include <cadastrophe/fdm.scad>
include <cadastrophe/ghosts.scad>
$fa = 2; $fs = 0.5;

part = "strut"; // [strut, fit-test, assembly, collide]

/* [Deck, measured to about 1 mm] */
deck_w     = 84;
deck_h     = 118;
deck_thick = 19.3;   // logo edge
deck_thin  = 13.5;   // opposite edge

/* [Tray] */
grip = 1.6;          // the deck bends the spring lip this far
leaf = 2.5;          // spring leaf
play = 0.7;          // beside the deck
rest = 6.4;          // plate behind the deck

/* [Pose: the deck's middle on the rig] */
reach   = 160;       // in front of the upright
inboard = 46;        // beside its inner face
height  = 20;        // above its top
yaw     = 22;        // towards the driver
tilt    = 20;        // leaning back

/* [Strut] */
strut_w = 22;
strut_h = 32;        // at the waist
seat    = 3.6;       // under the washers. Thicker is hollow inside, and tightening would crush it

/* [Cable] */
cable      = 3;      // measured, about
cable_play = 1.2;    // the groove is this much wider than the cable
clip_bite  = 0.2;    // the clips are this much narrower
clip_l     = 5;

/* [Fit test] */
fit_h = 18;          // the lowest slice of the tray

// --- derived: tray (deck frame) ---
lap      = CADA_LAP;
eps      = CADA_EPS;           // keeps faces that would coincide apart
lean     = (deck_thick - deck_thin) / 70.5;
function back(x) = deck_thin + lean * (x + 35.4);   // the deck's sloping back
function at_back(x, d) = [x, back(x) + d];
out      = deck_w / 2;
top      = deck_h / 2;
floor_t  = 4.6;
bed      = -top - floor_t;
crown    = top - 3;
spine    = back(12);
wall_in  = out + play;
wall_out = wall_in + 3.2;
wrap_in  = -out - play - 0.5;    // the leaf's bend round the thin edge
wrap_out = wrap_in - 2.4;
lip_tip  = -out + 4;
strain   = 1.5 * leaf * grip / (12 - wrap_in)^2;

// --- derived: strut ---
pad_t   = 9;
neck_top = 30;
waist   = bed + strut_h;
rib     = spine + rest + 5.4;
high_c  = -25;                   // upper bolt
bolt_a  = 20;                    // the slot's middle

// Rig point to deck frame.
rig = xrot(tilt) * move([0, 0, -height]) * zrot(yaw) * move([inboard, reach, 0]);
function spot(a, b, c) = apply(rig, [a, b, c]);
function sole(a, b) = height + (bed - ((a + inboard) * sin(yaw) + (b + reach) * cos(yaw)) * sin(tilt)) / cos(tilt);
function below(a, b) = point2d(spot(a, b, sole(a, b)));
low_c   = sole(bolt_a, 0) + 15;  // lower bolt

assert(clip_bite >= 0 && clip_bite <= 0.6, "the clips would keep the cable out again");
assert(cable_play >= 0.6, "groove too narrow to press the cable in");
assert(strain <= 0.01, "spring leaf bends too far for PLA");
assert(deck_thick >= 17 && deck_thick - deck_thin >= 3, "the tray is drawn for a wedge at least 17 mm thick at the logo edge");
assert(high_c - low_c >= 40, "bolts too close together: lower the deck or raise strut_h");

// ---------------------------------------------------------------------
// tray (deck frame)
// ---------------------------------------------------------------------
module slab(h, path, r = 0) up(bed) linear_extrude(h) polygon(is_list(r) ? round_corners(path, radius = r) : path);
// Side view [y, z] between x0 and x1.
module side(x0, x1) right(x0) rotate([90, 0, 90]) linear_extrude(x1 - x0) children();
// Front view [x, z] between y0 and y1.
module front(y0, y1) back(y1) xrot(90) linear_extrude(y1 - y0) children();

// The rest behind the deck. Only its ridge at x = 0 touches, so a key press goes
// into the ridge and the solid right-hand lip, never into the spring.
module rest_plate()
    slab(crown - bed, [
        at_back(-4.1, 2.6 + eps), at_back(-1.8, 0), at_back(1.8, 0), at_back(2.4, 0.6),
        at_back(17, 0.6), at_back(18.5, 2.6), at_back(28, 2.6), at_back(29.5, 1.4), at_back(wall_out, 1.4),
        at_back(wall_out, rest), at_back(34, rest), at_back(28, rest + 3), at_back(12, rest + 3.7 - eps),
        at_back(11.8, rest), at_back(-4.1, rest - eps)]);

// A long spring from the spine to the deck's thin edge, round it and in front of
// the plate. bend is how far the lip is pushed forward.
module spring(bend = 0) {
    function face(x) = spine + rest + 1.2 - 0.05 * (12 - x);
    module strip() slab(top + 3 - bed, [
        [14 + eps, face(14)], [wrap_in, face(wrap_in)], [wrap_in, grip], [lip_tip, grip], [lip_tip, grip - 2],
        [lip_tip - 1.2, grip - 3.2], [wrap_out, grip - 3.2], [wrap_out, face(wrap_out) + leaf], [14 + eps, face(14) + leaf]],
        [0, 1.6, 0.5, 0.4, 0.4, 0.8, 2.4, 4, 0]);
    k = bend / (12 - lip_tip);
    multmatrix([[1, 0, 0, 0], [k, 1, 0, -12 * k], [0, 0, 1, 0]]) {
        // the leaf's top falls from the catch to the level of the rest
        difference() {
            strip();
            leaf_top = spine + rest - 0.6;
            side(-50, 16) polygon([[8, top + 5.1], [leaf_top, crown], [leaf_top + 11, crown], [leaf_top + 11, 80], [8, 80]]);
        }
        // catch over the deck's upper corner, with a slope that lets the deck in
        corner = out + top - 1.77;
        difference() {
            front(-grip + 0.2, grip + 1.7) polygon([
                [wrap_in - 1, corner + wrap_in - 1], [lip_tip + 1, corner + lip_tip + 1],
                [lip_tip + 1, top + 5], [wrap_in - 1, top + 5]]);
            side(lip_tip - 10, lip_tip + 3) polygon([[grip + 1.8, top + 3.2], [grip + 1.8, top + 11], [grip - 6, top + 11]]);
        }
        // finger tab: pull it forward and lift the deck out
        front(grip - 3.2, grip + 0.4) polygon(round_corners([
            [wrap_out + 1, 14], [wrap_out + 1, 52], [wrap_out - 5, 52], [wrap_out - 8.5, 48.5], [wrap_out - 8.5, 23.5]],
            radius = [0, 0, 3, 3, 3]));
    }
}

// Between the deck and the leaf: a hard pull on the lip lands here after about 5 mm.
// Its foot is thicker and turns forward beside the case, or a knock from above
// would peel the floor off it.
module stop_finger() {
    function face(x) = back(x) + grip * (out - x) / 80 + 0.3;   // behind the deck even before the lip bends
    slab(68, [at_back(-34, 2.6), at_back(-3, 2.6), at_back(-3, rest), at_back(-34, rest)], [0.6, 0, 0, 0.6]);
    slab(12.4, [[-39, face(-39)], [-3, face(-3)], at_back(-3, rest - eps), at_back(-34, rest - eps), at_back(-39, 3.8)],
        [0.6, 0, 0, 0.6, 0.6]);
    slab(18, [[-out + 0.3, 5], [-40.1, 5], [-40.1, face(-39) - 1.2], [-38.9, face(-38.9) + eps], [-34, face(-34) + eps],
        at_back(-34, rest - 2 * eps), at_back(-39, rest - 0.6), [-out + 0.3, back(-39) + 2.6]],
        [0.6, 0.6, 1, 0, 0, 0, 1, 1]);
}

// The logo side: a fixed lip that ends below the cable, so the deck drops in from
// above with its cable attached.
module lip_wall() difference() {
    slab(-bed - 4, [
        [wall_in, back(wall_in) + 2], [wall_in, 0], [out - 4, 0], [out - 4, -1.6], [out - 3, -2.8],
        [wall_out - 1.6, -2.8], [wall_out, -1.2], [wall_out, back(wall_out) + 2]],
        [0, 0.4, 0.4, 0.4, 0.8, 0, 0, 0]);
    side(wall_in - 6, wall_in + eps) polygon([[0.5, -6.5], [-2, -4], [-2, -3], [0.5, -3]]);
}

// The step stands behind the deck's front plate. Without it, a knock from above
// lands on the floor's front edge and peels the floor off the finger.
module tray_floor() {
    rear = [[wall_in + 1, back(wall_in) + 3.4], at_back(-34, 4), [-out + 0.3, back(-34) + 2.6]];
    slab(floor_t, concat([[-out + 0.3, 4], [lip_tip + 1.8, 4], [lip_tip + 1.8, 0.6], [wall_in + 1, 0.6]], rear),
        [1.5, 0, 1.5, 0, 0, 0, 1.5]);
    slab(floor_t + 1.8, concat([[-out + 0.3, 4.6], [wall_in + 1, 4.6]], rear), [1.5, 0, 0, 0, 1.5]);
}

// Hides the cable where it turns back. It ends early, so that a straight key
// passes it on the way to the upper bolt.
module cable_wing() {
    tip  = wall_out + 13;
    edge = tip - (wall_out - 1.6) - 2.8;
    rear = max(deck_thick - 4.2, edge + 3);
    slab(-bed + 9, [[wall_out - 1.6, -2.8], [tip, edge], [tip, rear], [tip - 2.4, rear], [tip - 2.4, edge + 1], [wall_out - 1.6, 0.6]],
        [1, 3, 1, 1, 2, 0]);
}

module tray(bend = 0) {
    difference() {
        union() { rest_plate(); spring(bend); }
        // round root for the leaf
        translate([11.8, back(11.8) + rest + 0.1, bed - lap]) cylinder(d = 2.2, h = 200);
    }
    stop_finger();
    lip_wall();
    tray_floor();
    cable_wing();
}

// ---------------------------------------------------------------------
// strut (deck frame)
// ---------------------------------------------------------------------
module on_rig() multmatrix(rig) children();
// Outline in the rig's [a, c], running from b0 to b1.
module along_b(b0, b1) on_rig() front(b0, b1) children();

// From above, in rig [a, b]: as wide as the upright at the back, and behind the
// solid right half of the tray in front. The bolts sit in the middle of its root:
// a root beside them bent the plate in a sideways knock.
module strut_plan() {
    function behind(x, s) = [x * cos(yaw) + s * sin(yaw) - inboard, s * cos(yaw) - x * sin(yaw) - reach];
    polygon(round_corners([
        [37.5, 14], [37.5, -30], [33, -72], behind(14 + strut_w, 46), behind(14 + strut_w, -60),
        behind(14, -60), behind(14, 40), [2.5, -pad_t - 16], [2.5, 14]],
        radius = [0, 60, 25, 25, 0, 0, 60, 30, 0]));
}

// What the side view [y, z] leaves out: high behind the tray, a waist, and up
// again on both sides of the upper bolt.
module strut_profile() {
    neck = neck_top - waist;
    s    = point2d([spot(bolt_a, -pad_t, -12).y, spot(bolt_a, -pad_t, -12).z]);
    p    = [[s.x - 42, waist], [s.x - 17, waist + (s.y - waist) * 0.36], s, s + [40, 40]];
    t    = [[1, 0], [0.534, 0.957], [0.481, 0.823], [0.820, 0.649]];
    function seg(i) = let (h = norm(p[i + 1] - p[i]) / 3) [p[i], p[i] + h * t[i], p[i + 1] - h * t[i + 1], p[i + 1]];
    polygon(concat(
        arc(cp = [rib + neck, neck_top], r = neck, angle = [180, 270]),
        [for (i = [0 : 2]) each bezier_curve(seg(i), splinesteps = 24)],
        [[p[3].x, 160], [rib, 160]]));
    translate([-rib - 3, crown]) square([2 * rib + 6, 200]);
    translate([-200, -200]) square([200 + spine + rest + 1.4, 400]);
}

module strut_body() difference() {
    on_rig() up(-150) linear_extrude(230) strut_plan();
    side(-150, 150) strut_profile();
    on_rig() {
        translate([-150, 0, -250]) cube([300, 80, 500]);        // the upright
        translate([-150, -110, -12 - eps]) cube([300, 120, 200]);     // its end cap's tongue
    }
    translate([-300, -300, bed - 300]) cube([600, 600, 300]);   // the print bed
}

module drop2d(d) rotate(90) teardrop2d(d, cap = 0.107 * d);

module bolt_holes() {
    along_b(-110, 5) for (c = [low_c, high_c]) translate([bolt_a, c]) drop2d(8.6);
    // straight ways for washer and key: the upper is open above, the lower leaves through the sole
    along_b(-110, -seat) {
        translate([bolt_a, low_c]) drop2d(18);
        translate([bolt_a, high_c]) { circle(d = 18); translate([-9, 0]) square([18, 60]); }
    }
}

// The cable lies loose in a groove in the sole, out of sight: in from the strut's
// outer side, out beside the upright's inner face. Only a few short clips are
// narrower than the cable: plastic this thick doesn't give, so a groove that is
// narrow all along keeps the cable out.
groove   = [[50, 52], [22, 52], below(6, -44), below(-16, -26)];
groove_w = cable + cable_play;
clip_w   = cable - clip_bite;
clip_z   = 0.9;                                  // top of a clip's narrow part
clip_at  = [0.2, 0.5, 0.8];                      // along the straight middle run
roof_z   = cable;                                // above this, a 45 degree roof with a short bridge
cable_z  = bed + clip_z + sqrt(max(0, cable^2 - clip_w^2)) / 2; // resting on the clips

// Half widths [x, z] from the sole up, mirrored to a closed outline.
function both_sides(half) = concat(half, reverse([for (p = half) [-p.x, p.y]]));

module groove_run(outline) path_sweep(outline, path3d(round_corners(groove, radius = 12, closed = false), bed), normal = UP);

module cable_groove() {
    w = groove_w / 2;
    difference() {
        groove_run(both_sides([[w + 0.5 + lap, -lap], [w, 0.5], [w, roof_z], [0.6, roof_z + w - 0.6]]));
        // clips: a slope to press the cable past, and one above that prints without support
        dir = groove[2] - groove[1];
        c   = clip_w / 2;
        for (t = clip_at) translate(point3d(groove[1] + t * dir, bed)) rot(from = BACK, to = point3d(dir))
            xrot(90) linear_extrude(clip_l, center = true) for (m = [0, 1]) mirror([m, 0])
                polygon([[c + 0.6 + 2 * lap, -2 * lap], [c, 0.6], [c, clip_z], [w + lap, clip_z + w + lap - c], [w + 3 * lap, -2 * lap]]);
    }
    // the way in slopes up the strut's side, so the cable bends into the groove instead of round an edge
    ramp = 8;
    wall = 14 + strut_w;
    hull() for (p = [[wall - ramp, -eps], [wall + lap, ramp + lap]])
        translate([p.x, groove[0].y, bed]) rotate([90, 0, 90]) linear_extrude(eps)
            polygon(both_sides([[w + eps, -lap], [w + eps, roof_z + p.y], [0.6, roof_z + w - 0.6 + p.y]]));
}
module groove_ghost() path_sweep(circle(d = cable), path3d(round_corners(groove, radius = 12, closed = false), cable_z + 0.05));

module strut(bend = 0) difference() {
    union() { strut_body(); tray(bend); }
    bolt_holes();
    cable_groove();
}

module to_bed() up(-bed) zrot(90) children();

// ---------------------------------------------------------------------
// ghosts
// ---------------------------------------------------------------------
// s shrinks it at every face that rests on the tray.
module deck(s = 0) {
    sleeve_y = 0.7 * deck_thick;
    up(s) {
        color("#17181b") {
            front(s, 2.8) rect([deck_w, deck_h], rounding = 4.9);
            translate([0, 0, 2.7 - top]) linear_extrude(deck_h - 5.4) polygon(round_corners(
                [[-38.5, 2.3], [38, 2.3], [35.1, deck_thick - s], [-35.4, deck_thin - s]], radius = [0, 0, 2, 2]));
            for (x = [-23.5, 23], z = [-44.2, 44.2]) translate([x, back(x) - 0.5, z]) xrot(-90) cylinder(d = 8, h = 2);
            side(35, 42.5) translate([sleeve_y, 0]) circle(d = 4.6);
        }
        color("#5b8def") front(-2, s + 0.01) for (i = [-1 : 1], j = [-2 : 2])
            translate([-2.5 + 19.3 * i, 19.4 * j]) rect(15, rounding = 2.4);
    }
}

module on_bolts() on_rig() for (c = [low_c, high_c]) translate([bolt_a, -seat, c]) xrot(90) children();

// The upright, with its wide faces inboard and outboard.
module upright(l) on_rig() translate([20, 40, -l / 2]) zrot(90) ghost_8040(l);

// From the deck, down behind the wing, through the groove and down the rig.
module cable_run(d = cable) {
    path = concat(
        [[42, 0.7 * deck_thick, 0], [51, 0.7 * deck_thick, 0], [51, 38, -8], [50, groove[0].y, -40], [45, groove[0].y, bed - 3]],
        [for (p = select(groove, 1, -2)) [p.x, p.y, cable_z]],
        [spot(-14, -24, -95), spot(-14, -10, -120), spot(-14, 25, -200)]);
    path_sweep(circle(d = d, $fn = 24), round_corners(path, radius = 8, closed = false));
}

module fit_test() intersection() {
    tray();
    translate([-200, -200, bed - lap]) cube([400, 400, fit_h + lap]);
}

if (part == "strut") to_bed() strut();
else if (part == "fit-test") to_bed() fit_test();
else if (part == "collide") {
    // must render EMPTY: the strut against the deck, the cable in its groove, the
    // upright, the washers and a straight hex key to each bolt
    intersection() {
        strut(bend = grip + 0.05);
        union() {
            deck(s = 0.05);
            groove_ghost();
            on_rig() translate([0, 0.05, -150]) cube([40, 80, 150]);
            on_bolts() up(0.05) { ghost_washer(8); cylinder(d = 13, h = 10); cylinder(d = 7, h = 260); }
        }
    }
}
else if (part == "assembly") zrot(-yaw) xrot(-tilt) {
    color("#f5b700") strut(bend = grip);
    deck();
    color("#7a8087") upright(260);
    color(GHOST_STEEL) on_bolts() { ghost_washer(8); up(1.6) ghost_bolt(8, 14); }
    color("#8f959b") on_bolts() down(seat) zrot(90) ghost_tnut();
    color(GHOST_BLACK) cable_run();
}
else assert(false, str("unknown part: ", part));
