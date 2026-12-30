// =====================================================================
//  X52 docks: a joystick and a handbrake that trade places on the raised
//  right rail of a GT Omega PRIME Lite, and two posts and a strut that hold
//  the throttle on the left for good.
//
//  Both units stand on a wedge-shaped foot of their own. The foot drops
//  straight down into one dock, and an orange lever hooks over its lower
//  bar. Pulling the lever down lifts the foot out by a cam.
//
//  DOCK frame (dock, lever and both feet): the rail's inner face on x = 0
//    with the dock towards -X, +Y away from the driver, z = 0 at the
//    rail's top.
//  POST frame: the left rail's outer face on x = 0, +X out from the rig,
//    z = 0 at the rail's top. The rail lies under x < 0.
//  STRUT frame: the upright's rear face on y = 0, upside down.
//  Every part is exported lying as it prints.
// =====================================================================
include <BOSL2/std.scad>
include <BOSL2/beziers.scad>
include <cadastrophe/fdm.scad>
include <cadastrophe/ghosts.scad>
$fa = 2; $fs = 0.5;

part = "dock"; // [dock, lever, brake-foot, stick-foot, throttle-post, throttle-strut, fit-test, race, fly, collide, collide-lift, collide-throttle]

/* [Fit: tune with the fit test] */
fit = 0.12;          // gap to each flank of the pocket. Below about 0.07 the foot sits higher than drawn

/* [Collision checks] */
lift = 14;           // a foot this far up on its way in or out

/* [Dock] */
half_top = 36;       // pocket's half length at its top and back
lean     = 6;        // taper of each flank
flare    = 24;       // undercut of the flanks
back     = 2.4;      // skin between foot and rail
thick    = 8;        // depth of the flanks
deep     = 74;       // foot's end below the rail's top
grip     = 8;        // under the washers: an M8x20 then reaches 10.4 into the slot
bolt_y   = 44;
heel     = 54;       // half length on the rail
box      = 19;       // over the lever's two cheeks

/* [Handbrake foot] */
plate_x   = -37;     // handbrake's middle, in from the rail
brake_top = 7.5;     // its underside above the rail's top
hole_a    = 35;      // its four bolts, across the rig
hole_b    = 86;      // and along it

/* [Joystick foot] */
stick_top = 84;      // joystick's underside above the rail's top
stick_x   = 40;      // its middle, out from the rail's inner face
stick_y   = 10;      // and ahead of the dock's middle
clear_z   = 60;      // lowest edge over the shifter's plate

/* [Throttle] */
post_h   = 196;      // top above the rail
post_mid = 120;      // throttle's middle, out from the rail
hole_dx  = 150;      // its two screws across: guess, measure first
hole_dy  = 150;      // and along: the distance between the posts
strut_run = 190;     // its front screw to the wheel upright: measure first

// --- shared ---
eps   = CADA_EPS;                 // keeps faces that would coincide apart
slope = tan(flare);
m8    = M8_CLEAR;
front = -back - thick;
pocket_floor = -75.4;
pivot = [-27, -81];               // lever's pin [x, z]
spring_y = -2.4;                  // spring beside the lever's middle
lever_w = 10;
rear  = -back - 0.1;              // the feet's back
tip   = -deep;
lip   = -62.5;                    // edge that the lever's hook holds
nose  = pivot.x + 4.5;
relief = 0.4;                     // flanks set back between their bearing bands
skin_t = 2;                       // the feet's sheet between the ribs
rail_bolts = [for (y = [-bolt_y, bolt_y], z = [-20, -60]) [y, z]];

function pocket_half(z) = half_top + z * tan(lean);
function foot_half(z)   = pocket_half(z) - fit;
function rib_out(z)     = foot_half(z) - (thick - 0.1) * slope - relief;

assert(fit >= -0.1 && fit <= 0.4, "fit is outside what the taper can take up");
assert(grip >= 7 && grip <= 9, "an M8x20 no longer suits this grip");
assert(hole_dx >= 140 && hole_dx <= 160 && hole_dy >= 140, "the screw slots only take 140 to 160");

// ---------------------------------------------------------------------
// helpers
// ---------------------------------------------------------------------
module xy(z0, z1) up(z0) linear_extrude(z1 - z0) children();
// Side view [y, z], from x0 to x1.
module yz(x0, x1) right(x0) rotate([90, 0, 90]) linear_extrude(x1 - x0) children();
// Front view [x, z], from y0 to y1.
module xz(y0, y1) back(y1) xrot(90) linear_extrude(y1 - y0) children();
module poly(p, r = 0) polygon(is_list(r) || r > 0 ? round_corners(p, radius = r) : p);
module bar(a, b, w, w2) hull() { translate(a) circle(d = w); translate(b) circle(d = is_undef(w2) ? w : w2); }
module at(p) translate(p) children();
// Solid between two outlines with the same number of points.
// n = steps in between, for walls that twist.
module loft_z(z0, p0, z1, p1, n = 0) skin([path3d(p0, z0), path3d(p1, z1)], slices = n);
module loft_x(x0, p0, x1, p1, n = 0) skin([[for (p = p0) [x0, p.x, p.y]], [for (p = p1) [x1, p.x, p.y]]], slices = n);
module both_y() for (m = [0, 1]) mirror([0, m, 0]) children();
function flip(p) = [for (q = p) [-q.x, q.y]];
function centred(w, l, c = [0, 0]) = move(c, rect([w, l]));

// ---------------------------------------------------------------------
// dock
// ---------------------------------------------------------------------
module dock() {
    function trap(h, x0, x1) = [[x0, h - (-back - x0) * slope], [x1, h - (-back - x1) * slope],
                                [x1, -h + (-back - x1) * slope], [x0, -h + (-back - x0) * slope]];
    difference() {
        union() {
            // skin on the rail: it ties the two jaws together
            yz(-back, 0) poly([[-46, -1.5], [46, -1.5], [46, -75], [-46, -75]]);
            // jaws, thick only round the bolts and beside the pocket
            yz(front, 0) both_x() poly([
                [24, -1.5], [heel, -1.5], [heel, -33], [heel - 13, -36.5], [heel - 13, -43.5], [heel, -47],
                [heel, -76], [31, -76], [31, pocket_floor + eps], [20, pocket_floor + eps]], [0, 8, 5, 4, 4, 5, 8, 0, 0, 0]);
            // skirt that carries the lever
            yz(-8.5, 0) poly([[-46, -70], [46, -70], [46, -76], [12, -98], [-12, -98], [-46, -76]]);
            cheeks();
        }
        loft_z(pocket_floor, trap(pocket_half(pocket_floor), front - 2, -back), 0.5, trap(pocket_half(0.5), front - 2, -back));
        // funnel, also at the back, so that a unit set down a little off still slides in
        loft_z(-4.5, trap(pocket_half(-4.5), front - 2, -back), 0, trap(pocket_half(0) + 5, front - 2, -back));
        xz(-pocket_half(-4), pocket_half(-4)) poly([[-back - 0.1, -5], [-back - 0.1, 1], [-0.4, 1], [-0.8, -1.5]]);
        yz(-6, 1) translate([0, -32.5]) rect([44, 49], rounding = 8);        // window behind the foot
        for (b = rail_bolts) {
            yz(front - 6, 1) at(b) circle(d = m8);
            yz(front - 6, -grip) at(b) circle(d = 18);
        }
        lever_room();
        xz(-40, 40) at(pivot) circle(d = 5.2);
    }
    // Stop beside the spring. Without it the spring would swing the lever across the
    // mouth of an empty dock. The lever meets it 12.5 degrees past shut.
    xz(2.7, 6) poly([[-22.4, pivot.y - 5.25], [-17.9, pivot.y - 5.55], [-3.6, pivot.y - 5.55],
                        [-3.6, pivot.y - 11], [-22.4, pivot.y - 8.5]]);
}
module both_x() for (m = [0, 1]) mirror([m, 0]) children();

// Cheeks for the lever's pin. The wall in front of them stops the open lever.
module cheeks() {
    f = pocket_floor - 0.6;
    xz(-box / 2, box / 2) poly([[0, f], [-34, f], [-39.5, -80], [-39.5, -88], [-32, -92.5], [0, -98]], [0, 3, 2, 3, 5, 0]);
    // thicker towards the skirt
    b = box / 2;
    loft_x(-22, [[-b, -78], [b, -78], [b, -83], [b, -91], [-b, -91], [-b, -83]],
        -6.5, [[-20, f], [20, f], [20, -84], [14, -96], [-14, -96], [-20, -84]], 8);
}

module lever_room() {
    slot = 11;
    xy(pocket_floor + 1 - 40, pocket_floor + 1) translate([(pivot.x - 11.5) / 2, 0]) rect([3.5 - pivot.x, slot]);
    xz(-slot / 2, slot / 2) poly([[pivot.x - 6, pocket_floor + 1], [pivot.x - 14, pocket_floor + 1],
                                  [pivot.x - 14, pivot.y + 1.4], [pivot.x - 6, pivot.y - 3.4]]);
    // the spring's room, and the seat that keeps its end in place
    xz(spring_y - 4.5, spring_y + 4.5) poly([[-20, pivot.y - 4.4], [-4, pivot.y - 4.4], [-4, -99], [-20, -99]]);
    yz(-5.5, -1.5) translate([spring_y, pivot.y - 9]) circle(d = 8.8);
}

// ---------------------------------------------------------------------
// lever (its pin at the origin, side view [x, z], x towards the rail)
// ---------------------------------------------------------------------
// The hook has five steps, each a bit lower than the last. The spring turns the
// lever in until the foot's edge stops at the step that suits how deep the foot
// sits. Every step leans so that a foot that is pushed up draws the hook in.
module lever() {
    step  = 0.6;
    meet  = 13.67;
    turn  = 5.5;
    edge  = 19.04 + 0.35;
    function on(r, a) = [r * sin(a), r * cos(a)];
    function root(k) = edge + step * (2 - k) + 0.12;
    function top(k)  = edge + step * (2 - k) - 0.13;
    steps = [for (k = [0 : 4]) each [on(top(k), meet + (2.5 - k) * turn), on(root(k), meet + (1.5 - k) * turn)]];
    xz(-lever_w / 2, lever_w / 2) difference() {
        union() {
            circle(d = 12.5);
            poly([[3, 0], [0.3, 18], [0.3, 21], [-9.5, 26], [-6.2, 0]]);
            // the point reaches past the steps, so a foot that sits too high keeps the lever well out
            poly(concat(steps, [[-4, 17], [-9.2, 24], [-8.8, 35], [-3, 38], [15, 22.5], [15.7, 20]]));
            // turned out at the top for a thumb
            polygon(concat(thumb_line + 3 * thumb_out, reverse(thumb_line - 3 * thumb_out)));
            // Cam that lifts the foot out as the lever opens. A landing foot closes the lever by it.
            bar([0, 0], [9.5, 0], 10, 7);
        }
        circle(d = 5.4);
    }
    // Tip that the spring pushes on. It passes dead centre as the lever opens, so the same
    // spring also holds it open. Narrower than the spring's inside, so that it can't slip off.
    xz(-lever_w / 2, -lever_w / 2 + 5.2) difference() { bar([4, -4.6], [8, -9], 6, 8); circle(d = 5.4); }
}
thumb_line = bezpath_curve([[-6, 32], [-5.92, 38.44], [-6.07, 45.08], [-10, 49], [-14.2, 53.18], [-22.71, 54.27], [-29, 49]], splinesteps = 20);
thumb_out = path_normals(thumb_line);

// ---------------------------------------------------------------------
// the wedge that both feet share
// ---------------------------------------------------------------------
function band(z) = let (h = foot_half(z)) [
    [front + 0.8, h - (thick - 0.9) * slope], [rear - 0.8, h - 0.7 * slope],
    [rear - 0.8, -h + 0.7 * slope], [front + 0.8, -h + (thick - 0.9) * slope]];

module wedge(top) {
    function trap(h) = [[front, h - thick * slope], [rear, h], [rear, -h], [front, -h + thick * slope]];
    loft_z(tip, trap(foot_half(tip) - relief), top, trap(foot_half(top) - relief));
    // only these bands bear on the pocket's flanks, level with the rail bolts
    loft_z(tip + 1, band(tip + 1), tip + 14, band(tip + 14));
    loft_z(-18, band(-18), -5, band(-5));
}
// Hollow between the ribs, down to the sheet.
module cell(top, rib) {
    function hollow(z) = centred(12, 2 * (rib_out(z) - rib), [rear - skin_t - 6, 0]);
    loft_z(tip - 1, hollow(tip - 1), top + 1, hollow(top + 1));
}
// Room for the hook, whose edge leans in so that the hook can't be pushed out, and a
// lead-in at the end, which also pushes a closed lever aside.
module hook_way() {
    t = tan(21.5);
    z = lip - eps;
    xz(-6.5, 6.5) poly([[nose - 1, z + t], [-7.5, z - (-7.5 - nose) * t], [-7.5, lip + 1], [nose - 1, lip + 1]]);
    xz(-40, 40) poly([[nose - 1, tip - 1], [nose - 1, tip + 3], [nose + 3, tip - 1]]);
}

// ---------------------------------------------------------------------
// handbrake foot
// ---------------------------------------------------------------------
brake_bolts = [for (x = [-1, 1], y = [-1, 1]) [plate_x + x * hole_a / 2, y * hole_b / 2]];

module brake_foot() {
    rib = 3.6;
    function rib_at(z, x0) = let (i = rib_out(z) - rib, o = rib_out(z)) [[x0, i], [front + 1.5, i], [front + 1.5, o], [x0, o]];
    difference() {
        union() {
            difference() { wedge(brake_top); cell(brake_top, rib); }
            // ribs that carry the handbrake's bolts straight to the flanks
            both_y() {
                loft_z(tip, rib_at(tip, front - 5), -46, rib_at(-46, front - 9));
                loft_z(-46, rib_at(-46, front - 9), brake_top, rib_at(brake_top, plate_x - 25));
            }
            // two ledges under the handbrake's plate
            i = rib_out(brake_top) - rib + eps;
            xy(0, brake_top) both_y() difference() {
                poly([[rear, i], [plate_x - 26, i], [plate_x - 26, 51.5], [plate_x + 26, 51.5], [rear, 37]], [0, 0, 8, 7, 2]);
                translate([plate_x, 42]) hexagon(id = 17);
            }
            // cross bars level with the bearing bands: the lower one is what the lever holds and lifts
            xy(-15, -10) translate([(rear + front) / 2, 0]) rect([rear - front, 60]);
            xy(tip, lip) poly([[rear, -24], [front, -24], [nose, -8], [nose, 8], [front, 24], [rear, 24]]);
        }
        hook_way();
        xy(-1, brake_top + 1) for (b = brake_bolts) at(b) circle(d = m8);
    }
}

// ---------------------------------------------------------------------
// joystick foot
// ---------------------------------------------------------------------
screw_a = [stick_x - 75, stick_y + 75];   // front left
screw_b = [stick_x + 75, stick_y - 75];   // rear right

module stick_foot() {
    top  = stick_top;
    rib  = 2.6;
    flat = 2.4;                 // strips that the joystick stands on
    seat = 8.4;                 // plastic under its two screws
    seat_b = 5.4;               // the rear right one carries less
    in_low = -26; in_high = -49; // the ribs' inboard edges
    lean_in = (in_low - in_high) / (top - tip);
    function inboard(z) = in_low - (z - tip) * lean_in;
    function inner(z) = rib_out(z) - rib;
    function out(z) = rib_out(z);
    side = (inner(top) + out(top)) / 2;
    ax = screw_a.x; ay = screw_a.y; bx = screw_b.x; by = screw_b.y;
    wall_b = by + 10.5;
    root_b = [-6, -side];
    root_c = [-6, side];
    end_b  = [bx - 17, wall_b];
    end_c  = [96, 78];
    arm_t  = 3;

    module ribs() {
        function rib_at(z) = let (x = inboard(z) + 0.2) [[x, inner(z)], [front + 1.5, inner(z)], [front + 1.5, out(z)], [x, out(z)]];
        both_y() loft_z(tip, rib_at(tip), top, rib_at(top));
    }
    // It prints upside down, so everything that faces up here slopes, but for the short bridge at the hook.
    module bars() {
        xz(-30, 30) poly([[rear - 1, -4], [rear - skin_t, -4], [front, -9.7], [front, -15], [rear - 1, -15]]);
        function beside(z) = [[nose - 1, 8], [nose, 8], [front, inner(z) + 0.05], [nose - 1, inner(z) + 0.05]];
        difference() {
            yz(nose, rear) poly([[-24, tip], [24, tip], [24, lip + 17], [7, lip], [-7, lip], [-24, lip + 17]]);
            both_y() loft_z(tip - 1, beside(tip - 1), -40, beside(-40), 8);
            xy(tip - 2, tip + 10) for (y = [-11, 11]) translate([-7.2, y]) rect([4.6, 10]);
        }
    }
    // Sheet on the ribs' inboard edges. It runs on to the front left screw, and leaves room for the lever.
    module sheet() {
        half = [[out(-72), -72], [out(-72) - 6, -72], [out(-34) - 12, -34], [out(-20) - 16, -20], [8, -10]];
        multmatrix([[lean_x, 0, -lean_z, inboard(0)], [0, 1, 0, 0], [lean_z, 0, lean_x, 0], [0, 0, 0, 1]])
            rotate([90, 0, 90]) linear_extrude(2.9) poly(concat(
                [[-out(top), top - 1], [ay + 16.6, top - 1], [ay + 16.6, top - 24], [74, 43], [54, 20], [46.5, 9],
                 [40.5, -3], [36, -15], [32.6, -28], [30, -41], [27.2, -54], [out(-67), -67]],
                half, reverse(flip(half))));
    }
    lean_n = norm([1, lean_in]);
    lean_x = 1 / lean_n;
    lean_z = lean_in / lean_n;

    module corner(dy) poly([[in_high + 1, side - 5], [in_high + 1, side - 18], [in_high + 8.5, side - 18], [in_high + 19, side - 5.5],
        [-20, side - 5.5], [rear - 7.5, side - 18], [-2.6, side - 18], [26, side + dy]]);
    module flats() xy(top - flat, top) {
        translate([rear - 4, 0]) rect([8, 2 * side]);
        for (y = [-side, side]) translate([-22.5, y]) rect([49, 12]);
        translate([in_high + 4.5, 16]) rect([9, 2 * side + 34]);
        corner(5.5);
        mirror([0, 1]) corner(-0.8);
        // wide corners, since the arms pull hardest there
        poly([[in_high + 8.5, side + 5.5], [in_high + 21, side + 5.5], [in_high + 8.5, side + 18]]);
        translate([ax - 1, ay]) rect([26, 36], rounding = [5, 0, 0, 5]);
        translate([bx, by]) rect([36, 24], rounding = [0, 0, 5, 5]);
        stroke([root_b, end_b], width = 12, endcaps = "butt");
        stroke([root_c, end_c], width = 12, endcaps = "butt");
        translate(end_c) circle(d = 18);
    }
    module pads() {
        xy(top - seat, top - 1) {
            translate([ax - 1, ay]) rect([25.8, 35], rounding = [5, 0, 0, 5]);
            translate(end_c) circle(d = 17);
            poly([[-48.9, 68], [-48.9, 54], [-38.1, 54], [-27, 68]]);
        }
        xy(top - seat_b, top - 1) translate([bx, by]) rect([35, 17], rounding = 5);
        // rims down from the strips
        xy(top - 12, top - 1) {
            poly([[in_high, ay - 18], [ax + 12, ay - 18], [ax + 12, ay + 14], [ax + 9.2, ay + 14], [ax + 9.2, ay - 15.2], [in_high, ay - 15.2]]);
            poly([[bx - 18, wall_b], [bx - 18, by - 12], [bx + 14, by - 12], [bx + 14, by - 9.2], [bx - 15.2, by - 9.2], [bx - 15.2, wall_b]]);
        }
        // gussets, and a fillet behind the front left pad. Moved onto the pad itself, it cracks first.
        xz(ay - 18 + eps, ay - 15.2 - eps) poly([[in_high, top - 1], [ax + 12, top - 1], [ax + 12, top - 11], [in_high + 13, top - 25], [in_high + 7.5, top - 42], [in_high + 6, top - 42]]);
        xz(ay + 14, ay + 16.6 - eps) poly([[in_high, top - 1], [ax + 8, top - 1], [ax + 8, top - 10], [in_high + 10, top - 16], [in_high + 5.3, top - 24], [in_high + 3.2, top - 24]]);
        xz(ay - 50, ay - 17) poly([[in_high + 1.5, top - seat + 1], [ax - 7.7, top - seat + 1], [ax - 7.7, top - seat - eps], [in_high + 2.5, top - seat - 5]]);
    }
    // The two arms, thicker along both edges, deeper towards the rail. At the rail each leans
    // with the side rib that it runs into, so the push along its lower edge goes into that rib.
    module arms() {
        function beam(y, low, z, w, t) = [
            [y - 5, top - 0.5], [y + 5, top - 0.5], [y + 5, top - flat], [y + t / 2, top - flat], [low + t / 2, z + 1.5 + w - t / 2], [low + w, z + 1.5],
            [low + w, z], [low - w, z], [low - w, z + 1.5], [low - t / 2, z + 1.5 + w - t / 2], [y - t / 2, top - flat], [y - 5, top - flat]];
        loft_x(-10, beam(root_b.y, root_b.y + 5.6, clear_z - 20, 4.6, 2.4), end_b.x + 1, beam(end_b.y, end_b.y, clear_z + 7, 2.8, 2.2), 12);
        loft_x(-10, beam(root_c.y, root_c.y - 9, clear_z - 19, 6.2, arm_t), end_c.x + 5, beam(end_c.y, end_c.y, clear_z + 3, 3, arm_t), 12);
        xz(wall_b - arm_t / 2, wall_b + arm_t / 2) poly([[end_b.x - 1, top - 1], [bx + 14, top - 1], [bx + 14, top - 10], [end_b.x - 1, clear_z]]);
    }
    difference() {
        union() {
            difference() { wedge(top); cell(top, rib); }
            ribs(); bars(); sheet(); flats(); pads(); arms();
        }
        hook_way();
        // Windows. The back one ends in an 18 mm bridge: with a point there the layers pull apart sooner.
        yz(-7, 1) translate([0, 42]) hexagon(id = 32);
        xz(-100, 100) poly([[-33, 40], [-17, 40], [-17, 20], [-23, 11], [-27, 11], [-33, 20]], 3);
        // one slot along and one across, so that any spacing from 140 to 160 fits
        xy(top - 11, top + 1) {
            bar([ax, ay - 10], [ax, ay + 10], 4.6);
            bar([bx - 10, by], [bx + 10, by], 4.6);
        }
    }
}

// ---------------------------------------------------------------------
// throttle post
// ---------------------------------------------------------------------
post_t   = 16;       // the stem
block_t  = 30;       // the block round the bolt: a washer fits inside
block_h  = 33.5;
pad_h    = 7.5;      // plastic under the throttle's screws
near     = post_mid - hole_dx / 2;
far      = post_mid + hole_dx / 2;
play     = 5;        // the screw slots are this much longer each way
post_bolt = [-20, -block_t / 2];

module post_side() {
    bend = [74, 112];
    x0 = near - play - 7;
    x1 = far + play + 4;
    module limbs() offset(r = -26) offset(r = 26) {
        bar([19, 14], bend, 50, 34);
        bar(bend, [far - play - 11, post_h - pad_h - 0.5], 34, 9);
        bar(bend, [near + play + 12, post_h - 4], 5);
        translate([-39.5, 0]) square([39.5, block_h]);
    }
    difference() {
        offset(r = 0.8) offset(r = -1.6) offset(r = 0.8) intersection() {
            union() {
                translate([x0, post_h - 3.8]) square([x1 - x0, 3.8]);
                poly([[x0, post_h], [near + play + 18, post_h], [near + play + 13, post_h - pad_h], [x0, post_h - pad_h]]);
                poly([[far - play - 20, post_h], [x1, post_h], [x1, post_h - pad_h], [far - play - 20, post_h - pad_h]]);
                limbs();
                poly([[0, block_h], [0, -32], [6, -32], [45, 2], [44, block_h]]);
            }
            translate([-50, post_h - 400]) square([300, 400]);
        }
        translate([-50, -50]) rect(100, rounding = 1.5);      // the rail
    }
}

module throttle_post() difference() {
    xz(-block_t, 0) post_side();
    // Thick round the bolt, then it fades into the stem. A step there would tear first.
    yz(-200, 250) poly([[-post_t, 76], [-post_t, post_h + 1], [-block_t - 1, post_h + 1], [-block_t - 1, block_h], [-block_t, block_h]]);
    // rounded out at the rail's edge, where a sharp inside corner would tear
    xz(-block_t - 1, 1) translate([-0.5, -3.3]) circle(d = 6);
    // A slit makes the slicer lay solid walls round it. These carry the bolt's pull past the sparse infill.
    xz(-block_t - 1, 1) {
        $fn = 16;
        for (x = [-33, -9]) bar([x, 9.6], [x, block_h - 5], 0.6);
        for (x = [[-36.5, -25], [-15, -3]], z = [2.8, 5.3]) bar([x[0], z], [x[1], z], 0.6);
        bar([-1, 8], [8, 6.5], 0.6);
        bar([-4, 11], [12, 11], 0.6);
    }
    // The bolt sits deep in the block, so that an M8x20 is long enough. The key goes in from above.
    xy(-1, block_h + 1) at(post_bolt) circle(d = m8);
    xy(grip, block_h + 1) at(post_bolt) rotate(-90) teardrop2d(17.6, cap = 1.64);
    xy(post_h - pad_h - 1, post_h + 1) for (x = [near, far]) translate([x, -post_t / 2]) bar([-play, 0], [play, 0], M4_CLEAR);
}

// ---------------------------------------------------------------------
// throttle strut
// ---------------------------------------------------------------------
strut_pad  = 8;                 // under the M8 washer
strut_tab  = 19;
strut_side = near - 20;         // sideways between its two bolts
strut_eye  = 4;                 // plastic under the throttle's screw
strut_bolt_z = strut_tab - 8.5;

module throttle_strut() {
    s = strut_side; r = strut_run; e = play + 7;
    start = [13.5, -strut_pad / 2];
    module trim() intersection() { children(); translate([s - 100, -r]) square([200, r]); }
    difference() {
        union() {
            xy(0, strut_eye) poly([[s - e, -r - 8], [s + e, -r - 8], [s + e, -r + 8], [s + 5, -r + 20], [s - 7.5, -r + 20], [s - e, -r + 8]], 3);
            // a flat strip with one rib on it buckles far later than a plain bar of the same weight
            xy(0, 1.6) intersection() { trim() bar(start, [s, -r], 10); translate([-9, -r - 20]) square([100, r + 40]); }
            xy(0, 10) trim() bar(start, [s - 1, -r + 9], 2.2);
            xy(0, strut_tab) poly([[16.5, 0], [-9, 0], [-9, -strut_pad], [9.5, -strut_pad], [11.5, -strut_pad - 9], [16.5, -strut_pad - 9]], 1);
        }
        xz(-strut_pad - 20, 1) translate([0, strut_bolt_z]) circle(d = m8);
        // the throttle's own front screw goes through here too
        xy(-1, strut_eye + 1) bar([s - play, -r], [s + play, -r], M4_CLEAR);
    }
}

// ---------------------------------------------------------------------
// as printed
// ---------------------------------------------------------------------
module bed_dock()  yrot(90) dock();                         // on its back
module bed_brake() up(rear) yrot(90) brake_foot();          // on its back
module bed_stick() up(stick_top) xrot(180) stick_foot();    // upside down, on the strips
module bed_lever() up(lever_w / 2) xrot(90) lever();
module bed_post()  zrot(post_turn) xrot(-90) throttle_post();
post_turn = 92.5;   // it only just fits the bed, and this keeps it off the A1's corners

// A slice through the pocket and through each foot's upper bearing band.
module fit_test() {
    module band_of(x0, h) intersection() { children(); translate([x0, -h, -20]) cube([1 - x0, 2 * h, 17]); }
    left(25) yrot(90) band_of(-20, 47) dock();
    up(rear) yrot(90) band_of(-17, 40) brake_foot();
    right(18) down(3) xrot(180) band_of(-17, 40) stick_foot();
}

// ---------------------------------------------------------------------
// ghosts and the assembled rig: x right, y away from the driver, z up from the floor
// ---------------------------------------------------------------------
dock_at  = [330, 205, 370];
post_at  = [for (s = [1, -1]) [-290, 130 - post_t / 2 + s * hole_dy / 2, 130]];
eye_at   = [post_at[0].x - near, post_at[0].y + post_t / 2, 130 + post_h - pad_h];
upright_at = [eye_at.x + strut_side, eye_at.y + strut_run, 0];

module on_post(i) translate(post_at[i]) zrot(180) children();
module on_strut() translate(eye_at) yrot(180) translate([-strut_side, strut_run, 0]) children();
module on_rail_bolts() for (b = rail_bolts) translate([-grip, b.x, b.y]) yrot(-90) children();
module on_brake_bolts() for (b = brake_bolts) translate([b.x, b.y, 0]) children();
module on_post_bolt() translate([post_bolt.x, post_bolt.y, grip]) children();
module on_strut_bolt() translate([0, -strut_pad, strut_bolt_z]) xrot(90) children();
module lying_8040(l) multmatrix([[0, 1, 0, 0], [0, 0, 1, 0], [1, 0, 0, 0], [0, 0, 0, 1]]) ghost_8040(l);

module bolt_set(d, l, washer_t, plastic) {
    ghost_washer(d);
    up(washer_t) ghost_bolt(d, l);
    down(plastic) zrot(90) ghost_tnut();
}

module rig() {
    translate([350, 190, 330]) lying_8040(420);
    translate([-270, 190, 90]) lying_8040(420);
    translate([upright_at.x, upright_at.y + 40, 300]) zrot(90) ghost_8040(340);
}

module handbrake() translate([plate_x, 0, brake_top]) {
    xy(0, 6) difference() { rect([52, 104], rounding = 6); for (x = [-1, 1], y = [-1, 1]) translate([x * hole_a / 2, y * hole_b / 2]) circle(d = m8); }
    yz(-9, 9) poly([[-45, 5], [44, 5], [44, 24], [-45, 24]]);
    yz(-29, 29) poly([[36, 18], [36, 34], [-10, 66], [-80, 60], [-98, 24], [-80, 18]], 4);
    path_sweep(circle(d = 18), smooth_path([[0, 20, 30], [0, 4, 110], [6, 6, 180], [11, 14, 262]], relsize = 0.3));
}
module handbrake_grip() translate([plate_x, 0, brake_top]) hull() for (p = [[7, 8, 175], [11, 14, 255]]) translate(p) cuboid([33, 33, 30], rounding = 14);

module x52_base() {
    up(0.05) cuboid([170, 170, 27], rounding = 26, edges = "Z", anchor = BOTTOM);
    up(26.9) prismoid([170, 170], [136, 136], h = 18, rounding1 = 26, rounding2 = 40);
}
module x52_stick() {
    x52_base();
    up(44) cyl(d = 104, h = 7, anchor = BOTTOM);
    up(50) cyl(d1 = 80, d2 = 34, h = 32, anchor = BOTTOM);
    slices = [[75, 62, 70, -2], [97, 50, 58, 0], [155, 42, 52, 4], [210, 48, 58, 12], [256, 58, 64, 18], [273, 44, 48, 20]];
    for (i = [0 : 4]) hull() for (q = [slices[i], slices[i + 1]]) translate([0, q[3], q[0]]) resize([q[1], q[2], 1]) cylinder(d = 50, h = 1);
}
module x52_throttle() {
    x52_base();
    yz(-42, 42) intersection() { translate([0, -25]) circle(r = 102); translate([-62, 41]) square([124, 60]); }
    yz(-20, 20) bar([10, 53], [97, 112], 34);
    hull() for (p = [[75, 120], [97, 138], [122, 120], [110, 95], [70, 105]]) translate([0, p.x, p.y]) xcyl(l = 104, d = 34, rounding = 12);
}

// flying: the joystick is in the dock. Otherwise the handbrake is.
module assembly(flying) {
    printed = "#f5b700";
    color("#7a8087") rig();
    color(printed) translate(dock_at) dock();
    color("#e8702a") translate(dock_at) translate([pivot.x, 0, pivot.y]) lever();
    color(GHOST_STEEL) translate(dock_at) on_rail_bolts() bolt_set(8, 20, 1.6, grip);
    color(GHOST_STEEL) translate(dock_at) translate([pivot.x, -box / 2, pivot.y]) xrot(90) {
        ghost_washer(5); up(1) ghost_bolt(5, 40); down(box + 5) ghost_nut(5);
    }
    if (flying) {
        color(printed) translate(dock_at) stick_foot();
        color("#4a5058") translate(dock_at) translate([stick_x, stick_y, stick_top]) x52_stick();
    } else {
        color(printed) translate(dock_at) brake_foot();
        color("#b3262b") translate(dock_at) handbrake();
        color(GHOST_BLACK) translate(dock_at) handbrake_grip();
        color(GHOST_STEEL) translate(dock_at) on_brake_bolts() { yrot(180) ghost_bolt(8, 25); up(brake_top + 6) ghost_nut(8); }
    }
    color(printed) on_post(0) throttle_post();
    color(printed) on_post(1) throttle_post();
    color(printed) on_strut() throttle_strut();
    color(GHOST_STEEL) for (i = [0, 1]) on_post(i) on_post_bolt() bolt_set(8, 20, 1.6, grip);
    color(GHOST_STEEL) on_strut() on_strut_bolt() bolt_set(8, 20, 1.6, strut_pad);
    color("#4a5058") translate([post_at[0].x - post_mid, 130, 130 + post_h]) x52_throttle();
}

// A head, its washer and a straight 6 mm key, all a hair off their seat.
module key_way(l) up(0.05) { ghost_washer(8); cylinder(d = 13, h = 9.7); cylinder(d = 7, h = l); }
// Room for a hex head, or for a socket head on a washer.
module brake_head() yrot(180) up(0.05) { cylinder(d = 15, h = 5.3); cylinder(d = M8_WASHER_D, h = 1.6); cylinder(d = M8_HEAD_D, h = 1.6 + M8_HEAD_H); }
module lever_at(a) translate([pivot.x, 0, pivot.y]) yrot(-a) lever();

if (part == "dock") bed_dock();
else if (part == "lever") bed_lever();
else if (part == "brake-foot") bed_brake();
else if (part == "stick-foot") bed_stick();
else if (part == "throttle-post") bed_post();
else if (part == "throttle-strut") throttle_strut();
else if (part == "fit-test") fit_test();
else if (part == "race") assembly(false);
else if (part == "fly") assembly(true);
// The next three must render EMPTY.
else if (part == "collide") {
    // each foot at home against the dock, the closed lever, the rail and the bolts
    intersection() {
        union() { dock(); lever_at(0); translate([0.02, -150, -80]) cube([40, 300, 80]); on_rail_bolts() up(0.05) { ghost_washer(8); cylinder(d = 13, h = 9.7); } }
        union() {
            brake_foot();
            stick_foot();
            on_brake_bolts() brake_head();
        }
    }
    intersection() { dock(); union() { lever_at(0); lever_at(50); on_rail_bolts() key_way(60); } }
}
else if (part == "collide-lift") intersection() {
    // each foot on its way straight up, with the lever open
    union() { dock(); lever_at(50); translate([0.02, -150, -80]) cube([40, 300, 80]); on_rail_bolts() up(0.05) { ghost_washer(8); cylinder(d = 13, h = 9.7); } }
    up(lift) union() { brake_foot(); stick_foot(); on_brake_bolts() brake_head(); }
}
else if (part == "collide-throttle") {
    // the post against the rail, its bolt and key, the throttle and the strut
    intersection() {
        on_post(0) throttle_post();
        union() {
            on_post(0) { xz(-150, 150) translate([-20.02, -40.05]) rect([40, 80], rounding = 1.5); on_post_bolt() key_way(60); }
            translate([post_at[0].x - post_mid, 130, 130 + post_h]) x52_base();
            down(0.05) on_strut() throttle_strut();
        }
    }
    intersection() {
        on_strut() throttle_strut();
        union() {
            translate([upright_at.x - 20, upright_at.y + 0.02, 100]) cube([40, 80, 300]);
            on_strut() on_strut_bolt() key_way(140);
        }
    }
}
else assert(false, str("unknown part: ", part));
