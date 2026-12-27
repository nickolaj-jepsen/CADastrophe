// =====================================================================
//  uniflag-wing — two-part mount for a Pimoroni Cosmic Unicorn on an
//  8040 upright. Successor to projects/uniflag.
//
//   * front — bezel and wing in one piece; prints face down.
//   * arm   — bolts to the rail (3x M8x14, two T-slots), closes the back of
//             the wing and carries the panel; prints standing as used.
//
//  Axes are the board's, seen by the driver: X right (outboard), Y away from
//  the driver, Z up; origin at the board's bottom-left corner on its BACK
//  face. The panel is square to the axes, so it is the rail that is yawed.
//  On the rail: s = along the face, backwards from its front corner;
//  d = out from the face.
// =====================================================================
include <BOSL2/std.scad>
include <cadastrophe/fdm.scad>
include <cadastrophe/ghosts.scad>
$fa = 2; $fs = 0.5;

part = "plate"; // [plate, front, arm, fit-test, assembly, collide]

/* [Rail] */
yaw       = 25;    // panel yaw toward the seat
rail_off  = 51;    // board's corner to the rail's face, square to it: the USB cable's room
rail_y    = -5;    // rail's front corner, Y

/* [Board] */
bd        = 204;
bd_r      = 3;
pcb_t     = 2;
usb_z     = 17;    // port centre
usb_y     = 3;     // plug centre behind the board's back

/* [Front] */
border    = 3.6;   // rim outside the board
lip       = 5;     // over the board's border
lip_rail  = 2.2;   // rail side: narrower, so the light sensor stays free
front_y   = -6;
wing_x    = -45.4; // wing's edge: the bed allows no more
sweep_h   = 104;   // height of the wing's curve
root_d    = 21;    // depth at the rail
tip_d     = 10.5;  // depth at the buttons
thumb_z   = 80;    // where that ends: a finger's width above the volume buttons
wall      = 3;
bevel     = 1.4;   // more would leave too little on the bed beside the buttons
skin_y    = -3.6;  // inside of the front skin
skin_t    = 2.6;   // behind the swept facet
rim_x     = 207.2; // outboard rim
thumb_x   = 203;   // rim beside the buttons, inside the board's edge

/* [Arm] */
foot_t    = 9;     // on the rail
seat_t    = 6.8;   // under the M8 washers
foot_s    = 76;    // foot's rear edge
floor_z   = -1.4;
brace_t   = 6;
arm_top   = 139;
spring_t  = 2;
leaf_z    = 88;    // side spring's lower edge at its root
leaf_w    = 14;
leaf_t    = 1.6;
stop_gap  = 0.3;   // solid stop to the board's back
brace_window = true;
rib_w     = 11;    // of the brace behind its window
plate_y   = [4, 10.4];  // plate behind the wing; its depth sets the M5's reach
shield_y  = [-3.5, -0.5];
shield_gap = 0.6;  // to the wing's edge
tooth_gap = 0.15;  // on the hook's 45 deg face; tune with the fit test

/* [Bolts] */
m8_len    = 14;
m8_wash_t = 1.6;
m8_rear_low  = [60, 22.5];   // [s, z]
m8_rear_high = [60, 113];
m8_front_z   = 68;           // lowest; moves up if the cable needs it
key_drop  = 16;    // keyhole travel
key_step  = 0.8;   // holds the washer in its seat
m5_len    = 14;
m5_wash_t = 1;
m5_room   = 1.2;   // past the bolt's tip: bolts run up to 0.35 long, and PLA gives under the head
m5_x      = -23.5;
m5_z      = [82, 125];
nut_y     = [-2.8, 2];

/* [Cable: checked envelope, not a measured plug] */
boot      = [35, 11, 14];  // L, Y, Z
cable_d   = 5;
cable_r   = 25;    // relaxed bend, centreline

lap = CADA_LAP;
eps = CADA_EPS;

// --- derived ---
n = [cos(yaw), sin(yaw)];
t = [-sin(yaw), cos(yaw)];
corner = [(-rail_off - rail_y * n.y) / n.x, rail_y];
function spot(s, d) = corner + s * t + d * n;
function s_at(y, d) = (y - corner.y - d * n.y) / t.y;   // s where depth d crosses Y
function s_of(p) = (p - corner) * t;
function d_of(p) = (p - corner) * n;
top_z = bd + border;

m8_grip = m8_len - m8_wash_t - seat_t;
m5_tip  = plate_y[1] + m5_wash_t - m5_len;
cable_x = -boot.x - cable_r;             // where the cable runs straight back
// foot starts behind the cable: s where the cable has come off the rail far enough
cable_s = s_of([cable_x, (foot_t + cable_d / 2 + 2 - rail_off - cable_x * n.x) / n.y]);
foot_s0 = max(40, ceil(cable_s));
m8_front = [20, max(m8_front_z, usb_z + cable_d / 2 + foot_s0 + 1.5 + 12.5 * 1.42 - 18)];
rib_a = [bd - 30, 21];                   // rib along the brace's rear edge
rib_b = spot(foot_s, 27);
tie_x = cable_x + 8;
function rib_y(x) = rib_a.y + (rib_b.y - rib_a.y) * (x - rib_a.x) / (rib_b.x - rib_a.x);
tie_y = rib_y(tie_x);

echo(str("rail corner ", corner, ", strip between wing and rail ", wing_x - corner.x));
echo(str("M8 thread past the rail face ", m8_grip, ", M5 tip at Y ", m5_tip));
echo(str("upper M8 thread past the rail face while hanging ", m8_grip - key_step));
echo(str("foot starts at s ", foot_s0, " below the cable's level"));

assert(m8_grip >= 5.5, "M8x14 reaches too little of the T-nut");
assert(m5_room >= 1, "M5 may press into the front face");
assert(m5_tip - m5_room - front_y >= 2, "skin in front of the M5 too thin");
assert(lip <= 7.25 - 0.5, "lip shades the LEDs");
assert(rim_x - wing_x <= 253, "front too wide for the 256 bed");
assert(yaw >= 25 && yaw <= 30, "only 25 to 30 deg have been checked");
assert(m8_front.y + 14 <= m5_z[1] - 20, "front bolt too high");
assert(d_of([-boot.x - cable_r * sin(90 - yaw), usb_y + cable_r * (1 - cos(90 - yaw))]) - cable_d / 2 >= 2,
       "cable bend touches the rail: raise rail_off");

// ---------------------------------------------------------------------
// planes: children are 2D
// ---------------------------------------------------------------------
module xz(y0, y1) translate([0, y1, 0]) rotate([90, 0, 0]) linear_extrude(y1 - y0) children(); // (x, z)
module yz(x0, x1) translate([x0, 0, 0]) rotate([90, 0, 90]) linear_extrude(x1 - x0) children(); // (y, z)
module xy(z0, z1) up(z0) linear_extrude(z1 - z0) children();
module on_rail() multmatrix([[t.x, 0, n.x, corner.x], [t.y, 0, n.y, corner.y], [0, 1, 0, 0]]) children(); // (s, z), out = d
module along_rail(s0, s1) multmatrix([[n.x, 0, t.x, corner.x + s0 * t.x], [n.y, 0, t.y, corner.y + s0 * t.y], [0, 1, 0, 0]])
    mirror([0, 0, 0]) linear_extrude(s1 - s0) children(); // (d, z)

// Minor arc from a to b; ccw as travelled.
function arc_to(a, b, r, ccw = true) =
    let (m = (a + b) / 2, v = b - a, l = norm(v), h = sqrt(max(0, r * r - l * l / 4)),
         c = m + (ccw ? 1 : -1) * h * [-v.y, v.x] / l,
         a0 = atan2(a.y - c.y, a.x - c.x), sw = 2 * asin(min(1, l / 2 / r)) * (ccw ? 1 : -1),
         k = max(3, ceil(abs(sw) / 3)))
    [for (i = [0:k]) c + r * [cos(a0 + sw * i / k), sin(a0 + sw * i / k)]];

// ---------------------------------------------------------------------
// front
// ---------------------------------------------------------------------
// One outline: a square whose rail side runs on as the wing, and whose
// outboard side draws in beside the buttons.
silhouette = let (
    r_top = 26, r_low = 2.4, r_out = 6, run = -wing_x - 2,
    r_side = (run * run + (sweep_h - r_top) ^ 2 - r_top ^ 2) / (2 * (run - r_top)),
    side = [r_side + wing_x, top_z - sweep_h], c_top = [-2, top_z - r_top],
    far = norm(side - c_top), meet = c_top + r_top * (c_top - side) / far,
    draw = rim_x - thumb_x, low = thumb_z, high = thumb_z + 34,
    r_thumb = (draw ^ 2 + (high - low) ^ 2) / (4 * draw), mid = [(thumb_x + rim_x) / 2, (low + high) / 2])
    deduplicate(concat(
        arc_to([thumb_x - r_out, -border], [thumb_x, -border + r_out], r_out),
        arc_to([thumb_x, low], mid, r_thumb, false), arc_to(mid, [rim_x, high], r_thumb),
        arc_to([rim_x, top_z - r_out], [rim_x - r_out, top_z], r_out),
        arc_to([-2, top_z], meet, r_top), arc_to(meet, [wing_x, side.y], r_side),
        arc_to([wing_x, -border + r_low], [wing_x + r_low, -border], r_low)), eps = 0.01);

// Above one crease the wing falls back at 45 deg toward the upright.
// Children: (outward from the crease, Y), run along it.
module crease(from, to) {
    v = unit([wing_x - (-1), -(sweep_h + 8.6)]);
    multmatrix([[v.y, 0, v.x, -1], [0, 1, 0, 0], [-v.x, 0, v.y, top_z]]) up(from) linear_extrude(to - from) children();
}

// Children see 45 deg flanks: X 168 is the tooth's tip, 8 deg back on each side,
// so the arm can swing while it hooks in.
module tooth_pair() for (m = [0, 1]) translate([168, 0, 0]) mirror([m, 0, 0]) zrot(8) children();

// Open at the top. 4.8 deep takes both common nut heights (4.0 and 4.7);
// the two bumps keep the nut from falling out again.
module nut_slot(z) xz(nut_y[0], nut_y[1]) translate([m5_x, z]) difference() {
    translate([0, 1.4]) rect([8.3, 12.4]);
    for (m = [0, 1]) mirror([m, 0]) polygon([[4.5, 4.4], [3.8, 5.2], [3.8, 5.8], [4.5, 6.6]]);
}

// Everything in front of the crease's 45 deg face goes.
module facet() crease(-60, 400) polygon([[0, front_y], [60, front_y + 60], [60, -40], [0, -40]]);

// Hollow for the plug and its bend: two ribs carry the M5s, and the skin
// follows the facet so the swept part keeps an even wall.
module hollow() difference() {
    xz(skin_y, 40) difference() {
        intersection() {
            offset(delta = -wall) polygon(silhouette);
            translate([-33.5, 100]) rect([60, 260]);
        }
        for (z = m5_z) translate([-30, z]) rect([60, 14]);
    }
    crease(-20, 200) let (k = skin_t * sqrt(2) + front_y) polygon([[-10, -20], [-10, -10 + k], [62, 62 + k], [62, -20]]);
}

// What the front gives up to the board, the arm, the plug and the fingers.
module front_room() {
    // no float in the depth: the springs press the board on the lip
    xz(-pcb_t, 40) translate([bd / 2, (bd - 0.65) / 2]) rect([bd + 1, bd + 0.85], rounding = bd_r);
    // depth tapers from the rail to the buttons
    xy(-20, 230) polygon([[-60, root_d], [wing_x, root_d], [rim_x, tip_d], [230, tip_d], [230, 60], [-60, 60]]);
    // the arm's seat, and room for its foot and strut
    xz(plate_y[0], 44) polygon([[-70, -1.5], [-3.4, -1.5], [-3.4, 139.7], [-35, 139.6], [-42.7, 120.1], [-70, 120.1]]);
    xz(9.4, 50) translate([-50, 106.6]) rect([30, 40]);
    xz(8, 48) translate([-4, 81]) rect([8, 115]);
    // plug, through the wall beside the board
    xz(skin_y, 36) translate([-2.4, usb_z - 1.75]) rect([5.2, 20.5], rounding = 1);
    // cable, open to the rail; the edge keeps a rib behind its bevel
    xz(-0.9, 40) translate([-46, 14.2]) rect([20, 31.6]);
    xz(-1.9, 38) translate([-2.5, 107]) rect([6, 34]);               // side spring
    xz(0, 38) translate([-2.5, 125]) rect([6, 30]);                  // backstop
    yz(-60, 190) translate([21.6, 2.1]) rect([40, 7.4]);             // brace, behind the board
    xz(-1.9, 38) translate([152.25, -0.05]) rect([105.4, 2.9]);      // lower spring and stops
    // beside the buttons only the slim rim in front of the board stays
    yz(200, 230) polygon(concat([[-pcb_t, -20]], arc_to([-pcb_t, thumb_z + 26], [tip_d + 1, thumb_z + 46], 40, false),
                                [[40, thumb_z + 46], [40, -20]]));
    xy(-10, 0.1) polygon([[200, -2], [230, -2], [230, 30], [174, 30], [174, 12.5]]);
}

module front() difference() {
    union() {
        difference() {
            // bevel along the whole outline, on the bed
            translate([0, root_d + lap, 0]) rotate([90, 0, 0])
                offset_sweep(silhouette, height = root_d + lap - front_y, top = os_chamfer(bevel));
            facet();
            hollow();
            front_room();
        }
        side_hook();
        tooth();
    }
    // window over the lit area
    xz(front_y - lap, 4) window2d();
    hull() {
        xz(front_y - 0.02, front_y) offset(delta = 0.6) window2d();
        xz(front_y + 0.58, front_y + 0.6) window2d();
    }
    for (z = m5_z) {
        translate([m5_x, plate_y[0] + lap, z]) xrot(90) cyl(d = M5_CLEAR, h = plate_y[0] + lap - m5_tip + m5_room, anchor = BOTTOM);
        nut_slot(z);
    }
}

module window2d() translate([(bd - lip + lip_rail) / 2, bd / 2]) rect([bd - lip - lip_rail, bd - 2 * lip], rounding = 5);

// The board's outboard edge slips under this, above the buttons.
module side_hook() xy(thumb_z + 47, 194) polygon([[205, -0.95], [201.6, 2.45], [201.6, 5.5], [205, 5.5]]);

// Holds the outboard end to the arm's tip: without it a light pull bends
// the front off its two bolts.
module tooth() tooth_pair() yz(-0.3, 3) polygon([[3.6, -2], [7.2, 1.6], [10, 1.6], [10, -2]]);

// ---------------------------------------------------------------------
// arm
// ---------------------------------------------------------------------
// Its edges stay a hair inside the foot and outside the rib, so no two faces coincide.
module brace2d() polygon([
    spot(foot_s - 3 * eps, eps), spot(foot_s0 + 2, eps), spot(foot_s0 + 2, 0.6), spot(s_at(shield_y[1], 0) - 1, 0.6), [wing_x - shield_gap - eps, shield_y[1] - 1], [wing_x - shield_gap - eps, plate_y[1]],
    [97, plate_y[1]], [101.5, 5.9], [101.5, 1.8], [174, 1.8], rib_a, rib_b - 3 * eps * t]);
// Saves 20 g: the brace works as a truss, so its middle does little.
module brace_window2d() if (brace_window) offset(r = 5) offset(delta = -5) polygon([
    [-38, 21], [78, 21], [78, rib_y(78) - rib_w], [-38, rib_y(-38) - rib_w]]);
module slit2d() translate([132, 1.8 + spring_t + 0.8]) hull() for (x = [-1, 1]) translate([23.2 * x, 0]) circle(d = 1.6, $fn = 24);
// 0.3 off the rail: the foot alone seats on it
module shield2d() polygon([spot(s_at(shield_y[0], 0.3), 0.3), [wing_x - shield_gap, shield_y[0]],
                           [wing_x - shield_gap, shield_y[1]], spot(s_at(shield_y[1], 0.3), 0.3)]);

// Above the cable the shield widens at 45 deg to the back plate, whose
// corner would otherwise start printing in mid-air.
module corner_box() difference() {
    xy(20, 126) polygon([spot(s_at(shield_y[0], 0.3), 0.3), [wing_x - shield_gap, shield_y[0]],
                         [wing_x - shield_gap, plate_y[1]], spot(s_at(plate_y[1], 0.3), 0.3)]);
    yz(-90, -30) polygon([[-20, 5.1], [20, 45.1], [20, 0], [-20, 0]]);
}

module arm(springs = true) difference() {
    union() {
        difference() {
            union() {
                xy(floor_z, floor_z + brace_t) brace2d();
                // rib along the rear edge, below the cable
                xy(floor_z, floor_z + 10.8) offset(delta = -eps)
                    polygon([rib_a, rib_a - [0, 5], spot(foot_s - 5, 26), spot(foot_s, 26), rib_b]);
                // in front of the cable, closing the strip between wing and rail
                xy(floor_z, 126) shield2d();
                corner_box();
                foot();
                back_plate();
                backstop();
                strut();
            }
            xy(-10, 20) { slit2d(); brace_window2d(); }
        }
        if (springs) { nose(); leaf(); }
        // solid stops: a push down lands here, not on the spring
        for (x = [[102, 108], [156, 162]])
            yz(x[0], x[1]) polygon([[2.4, floor_z], [-0.4, floor_z], [-0.4, -0.6], [1.8, 1.6], [2.4, 1.6]]);
    }
    // slot for the front's tooth, open at the tip
    yz(164, 175) let (y = 5.6 - tooth_gap * sqrt(2)) polygon([[y - 1.5, -1.5 - lap], [y - 1.5, -1.5], [y + 1.8, 1.8], [12, 1.8], [12, -1.5 - lap]]);
    // M8: lower rear and front, then the keyhole
    for (p = [m8_rear_low, m8_front]) on_rail() translate(p) {
        down(lap) rotate(90) teardrop_hole(M8_CLEAR, 40);
        up(seat_t) linear_extrude(30) circle(d = M8_WASHER_D + 1);
    }
    on_rail() translate(m8_rear_high) {
        down(lap) linear_extrude(40) {
            rotate(90) teardrop2d(M8_CLEAR);
            translate([0, -key_drop / 2]) rect([M8_CLEAR, key_drop]);
            translate([0, -key_drop]) circle(d = M8_WASHER_D + 1.5);
        }
        up(seat_t) linear_extrude(30) circle(d = M8_WASHER_D + 1);
        // on the way there, a step keeps the washer in and the bolt deep in its T-nut
        up(seat_t + key_step) linear_extrude(30) translate([0, -key_drop / 2]) rect([M8_WASHER_D + 1, key_drop]);
    }
    for (z = m5_z) translate([m5_x, plate_y[1] + lap, z]) xrot(90) down(lap) rotate(90) teardrop_hole(M5_CLEAR, 20);
    for (z = m5_z) xz(plate_y[1], 30) translate([m5_x, z]) circle(d = 10.5);
    // tie hole through the rib, under the cable
    translate([tie_x, tie_y, floor_z + brace_t + 1.4]) zrot(atan2(rib_b.y - rib_a.y, rib_b.x - rib_a.x))
        cuboid([5, 30, 2.4], rounding = 0.6, edges = "Y");
    // squish on the bed would hold the foot off the rail
    up(floor_z) foot_relief() brace2d();
}

// Its front part starts above the cable, on a 45 deg slope.
module foot() {
    zc = usb_z + cable_d / 2 + 4;
    on_rail() linear_extrude(foot_t) difference() {
        polygon([[foot_s0, floor_z], [foot_s, floor_z], [foot_s, 126], [3.5, 126], [3.5, zc + foot_s0 - 3.5], [foot_s0, zc]]);
        translate([foot_s, 126]) rotate(180) mask2d_roundover(8);
    }
    // wedge between brace and foot, under the washer and the cable
    along_rail(foot_s0, foot_s - 2) polygon([[foot_t - 1, 12], [foot_t, 12], [foot_t + 8, 4], [foot_t - 1, 4]]);
    // gusset behind the lower bolt
    along_rail(foot_s - 5.5, foot_s) polygon([[foot_t - 1, 3], [20, 3], [20, 10], [foot_t, 52], [foot_t - 1, 52]]);
}

// Closes the back of the wing. Its underside and top run at the slopes of
// the wing in front of it.
module back_plate() difference() {
    xy(36, arm_top) polygon([spot(s_at(plate_y[0], 0.3), 0.3), [-15, plate_y[0]], [-15, plate_y[1]], spot(s_at(plate_y[1], 0.3), 0.3)]);
    xz(-1, 20) polygon([[-70, 20], [-70, 26.5], [10, 106.5], [10, 20]]);
    xz(-1, 20) polygon([[-34.2, 139.2], [-45.2, 111.4], [-80, 111.4], [-80, 150], [-34.2, 150]]);
}

module strut() intersection() {
    union() {
        xz(9.6, 19.6) polygon([[-61, 126], [64, 1], [82, 1], [-43, 126]]);
        xz(9.6, 15.6) polygon([[66, 1], [171, 1], [171, 7], [45, 38]]);
    }
    on_rail() translate([-100, -50, 0.5]) cube([400, 300, 400]);
}

// Lower spring: a strip held at both ends; its 45 deg nose pushes the board
// up and forward onto the lip. Drawn unbent, 0.7 into the board.
// Narrow, with flared roots: the strip's free length is what keeps its stress low.
module nose() intersection() {
    yz(120, 144) polygon([[2.4, floor_z], [-0.8, floor_z], [-0.8, -0.1], [1.8, 2.5], [2.4, 2.5]]);
    xy(-5, 5) polygon([[129, -2], [135, -2], [135, 0.6], [136.5, 1.85], [136.5, 3], [127.5, 3], [127.5, 1.85], [129, 0.6]]);
}

// Side spring: presses the rail-side edge forward, and outboard under the hook.
module leaf() difference() {
    xy(80, 124) polygon([[-17, 4], [-1.8, 4], [-1.8, -0.65], [-0.2, -0.65], [3.2, 2.75], [3.2, 4 + leaf_t], [-17, 4 + leaf_t]]);
    slope(leaf_z - 40, leaf_z);
    slope(leaf_z + leaf_w, leaf_z + 70);
    yz(-1.9, 5) polygon([[4.3, 70], [4.3, leaf_z + 13.4], [-2, leaf_z + 19.7], [-2, 70]]);
}
// Everything between two 45 deg planes, given by their heights at X -15.
module slope(z0, z1) xz(-3, 12) polygon([[-20, z0 - 5], [10, z0 + 25], [10, z1 + 25], [-20, z1 - 5]]);

// Solid stop just behind the board's edge: a push on the upper corner lands
// here and not on the leaf.
module backstop() difference() {
    z = leaf_z + leaf_w + 1.5;
    xy(90, arm_top) polygon([[-17, 4.02], [-2.6, 4.02], [-2.6, stop_gap], [3, stop_gap], [3, plate_y[1] - 0.02], [-17, plate_y[1] - 0.02]]);
    slope(z - 60, z);
    yz(-2.7, 5) polygon([[4.3, 80], [4.3, z + 12.7], [-2, z + 19], [-2, 80]]);
}

// ---------------------------------------------------------------------
// print poses
// ---------------------------------------------------------------------
arm_turn = -28;  // narrower than the bed this way, with room for a brim
module front_print() up(-front_y) xrot(90) children();
module arm_print() up(-floor_z) zrot(arm_turn) children();

// Both parts around the tooth, the lower spring and its stops.
module fit_test() {
    module crop() intersection() { children(); translate([98, -10, -5]) cube([80, 40, 13]); }
    front_print() crop() front();
    translate([0, 25, 0]) up(-floor_z) crop() arm();
}

// ---------------------------------------------------------------------
// stand-ins. Heights on the board's back and the plug are guesses.
// ---------------------------------------------------------------------
UNLIT = "#62676d";
module rear(x, z, size, y1, y0 = 0) xz(y0, y1) translate([x, z]) rect(size);
module board2d() translate([bd / 2, bd / 2]) rect([bd, bd], rounding = bd_r);
module leds(lit) xz(-pcb_t - 0.5, -pcb_t) for (i = [0:31], j = [0:31]) if ((floor(i / 4) + floor(j / 4)) % 2 == lit)
    translate([9 + 6 * i, 9 + 6 * j]) square(3.5, center = true);
module sensor() rear(4, 116, [2, 3], -pcb_t, -pcb_t - 0.8);
module pico() rear(27.5, usb_z, [51, 21], 1);
module rear_metal() {
    rear(3, usb_z, [5.6, 7.6], 3.7, 1);
    rear(42, usb_z, [12, 10], 2.6, 1);
    translate([143, 4, 36]) xrot(-90) cyl(d = 17, h = 2.5, anchor = BOTTOM);
}
module rear_plastic() {
    translate([143, 0, 36]) xrot(-90) cyl(d = 30, h = 4, anchor = BOTTOM);
    rear(25, usb_z, [7, 7], 1.9, 1);
    for (z = [44.6, 56.8, 68.8, 80.8]) rear(2.7, z, [5, 6], 3.5);
    for (z = [9.2, 21.1, 37, 57.4, 69.3]) rear(bd - 2.7, z, [5, 6], 3.5);
    rear(107, 20, [5, 5], 3);
}
module connectors() {
    for (x = [80, 90]) rear(x, 2.6, [6, 4.6], 3);
    rear(119, 18, [6, 8], 8);
}
module components() { pico(); rear_metal(); rear_plastic(); connectors(); sensor(); }

// boot l long, pulled out by `out`, then a 90 deg bend of radius r and a straight run
module plug(l, r, out = 0, run = 40, grow = 0) {
    x = -l - out;
    translate([x, usb_y, usb_z]) cuboid([l, boot.y, boot.z] + grow * [0, 2, 2], rounding = grow > 0 ? 0 : 2, edges = "X", anchor = LEFT);
    path_sweep(circle(d = cable_d + 2 * grow, $fn = 24),
        [for (p = concat([[x + 1, usb_y]], arc_to([x, usb_y], [x - r, usb_y + r], r, false), [[x - r, usb_y + r + run]])) [p.x, p.y, usb_z]]);
}
// as it lies when tied: down onto the rib past the bend
module tied_plug() {
    translate([-boot.x, usb_y, usb_z]) cuboid([boot.x - 0.2, boot.y - 2, boot.z - 4], rounding = 2, edges = "X", anchor = LEFT);
    a = arc_to([-boot.x, usb_y], [-boot.x - cable_r, usb_y + cable_r], cable_r, false);
    y_tie = tie_y;
    path_sweep(circle(d = cable_d, $fn = 24), smooth_path(concat([[-boot.x + 1, usb_y, usb_z]], [for (p = a) [p.x, p.y, usb_z]],
        [[cable_x + 3, tie_y - 18, 14.5], [tie_x, tie_y, 12.2], [tie_x + 2, tie_y + 18, 9], [tie_x, tie_y + 45, -20]]), relsize = 0.4, splinesteps = 6));
}
module cable_tie() translate([tie_x, tie_y, 0]) zrot(atan2(rib_b.y - rib_a.y, rib_b.x - rib_a.x) + 180)
    yz(-1.8, 1.8) difference() {
        hull() { translate([0, 6.2]) rect([7.6, 1]); translate([0, 12.2]) circle(d = cable_d + 2.4); }
        hull() { translate([0, 6.7]) rect([5.4, 0.1]); translate([0, 12.2]) circle(d = cable_d); }
    }

module rail(l = 330) { p = corner + 40 * t - 20 * n; translate([p.x, p.y, 90]) zrot(yaw - 90) ghost_8040(l); }
module m8_set(grow = 0) for (p = [m8_rear_low, m8_rear_high, m8_front]) on_rail() translate(p) {
    up(seat_t) ghost_washer(8);
    up(seat_t + m8_wash_t) ghost_bolt(8, m8_len);
    zrot(90) ghost_tnut();
}
module m5_set(gap = 0) for (z = m5_z) translate([m5_x, 0, z]) xrot(-90) {
    up(plate_y[1] + gap) ghost_washer(5);
    up(plate_y[1] + m5_wash_t + gap) ghost_bolt(5, m5_len);
    up(nut_y[1] - 4 - gap) zrot(30) ghost_nut(5);
}

module fingers() for (z = [9.2, 21.1, 37, 57.4, 69.3]) translate([bd, 1.7, z]) yrot(90) cyl(d = 20, h = 30, anchor = BOTTOM);
// 6 mm hex key and a hand's width of straight room behind each M8; 4 mm for the M5s
module keys() {
    for (p = [m8_rear_low, m8_rear_high, m8_front]) on_rail() translate(p) up(seat_t + m8_wash_t) cyl(d = 13.4, h = 80, anchor = BOTTOM);
    for (z = m5_z) translate([m5_x, plate_y[1] + 0.1, z]) xrot(-90) cyl(d = 9, h = 80, anchor = BOTTOM);
}

module collide() intersection() {
    union() {
        xz(-pcb_t + 0.05, -0.05) offset(delta = -0.05) board2d();
        components();
        plug(35, 25, grow = 0.98);           // relaxed
        plug(40, 20, grow = 0.98);           // long boot
        plug(35, 15, out = 6, grow = 0.98);  // pulled free
        fingers();
        keys();
        m5_set(0.05);
        on_rail() translate([0, -30, -20.05]) cube([80, 260, 20]);
        difference() { m8_set(); on_rail() translate([-50, -50, -50]) cube([200, 300, seat_t + 50.02]); }
    }
    // the springs are meant to press into the board, so they are left out
    union() { front(); arm(springs = false); }
}
// the arm seats flat on the front, so it is backed off a hair
module collide_parts() intersection() { front(); translate([0, 0.03, 0.03]) arm(springs = false); }

if (part == "front") front_print() front();
else if (part == "arm") arm_print() arm();
else if (part == "fit-test") fit_test();
else if (part == "collide") { collide(); collide_parts(); }
else if (part == "assembly") {
    color("#ff6a13") front();
    color("#ff6a13") arm();
    color(GHOST_ALU) rail();
    color(GHOST_STEEL) m8_set();
    color(GHOST_STEEL) m5_set();
    color(GHOST_BLACK) xz(-pcb_t, 0) board2d();
    color("white") leds(1);
    color(UNLIT) leds(0);
    color("#2f8f57") pico();
    color(GHOST_STEEL) rear_metal();
    color(UNLIT) rear_plastic();
    color("#f4f4f0") connectors();
    color("#f4f4f0") sensor();
    color("#8a9097") tied_plug();
    color("#f4f4f0") cable_tie();
}
else if (part == "plate") {
    front_print() front();
    translate([20, 100, 0]) arm_print() arm();
}
