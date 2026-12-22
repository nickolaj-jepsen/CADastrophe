// =====================================================================
//  Bag comb — a strip of snap slots that zip-ties to a perforated steel
//  panel and holds big (50-80 l) bags by one bunched corner.
//
//  A bunched corner drops into a wide V, clicks past a narrow throat and
//  sits in a round eye. The shelf rises toward the user, so a hanging
//  bag settles into its slot. Strips sit side by side: the end fingers
//  carry half ribs, so two neighbours add up to one full rib.
//
//  PRINT frame (what this file exports): shelf underside on z = 0,
//    X = along the strip . -Y = toward the user . Z = up off the shelf.
//    The back plate leans `tilt` over the shelf (self-supporting), and
//    layers run along the fingers, so a bag's weight bends them in-plane.
//  WALL frame (assembly + back plate maths): panel face on y = 0, Z = up.
//    wall -> print is xrot(tilt); print -> wall is xrot(-tilt).
// =====================================================================
include <BOSL2/std.scad>
include <BOSL2/rounding.scad>
include <cadastrophe/fdm.scad>
include <cadastrophe/hardware.scad>
$fa = 2; $fs = 0.5;

part = "comb"; // [comb, coupon, assembly, collide]

/* [Slots] */
slots     = 6;      // slots per strip
step      = 35;     // slot spacing
reach     = 48;     // shelf depth, along the shelf
mouth     = 26.5;   // V opening at the front edge, before the tips are rounded
neck      = 4.0;    // TRUE narrowest gap -> THE grip knob (tune with part="coupon")
eye_d     = 7;      // eye behind the throat
eye_y     = 16;     // eye centre, from the back edge of the shelf
lip_r     = 2.4;    // throat lip radius
tip_r     = 2.4;    // fingertip corner radius

/* [Shelf + back plate] */
thick     = 7;      // shelf thickness
tilt      = 12;     // shelf rise toward the user
tall      = 48;     // back plate height
plate_t   = 4;
plate_r   = 8;      // back plate top corners
cove_r    = 3;      // plate/shelf junction: this corner is pulled ACROSS the layers
soft_r    = 1.2;    // shelf top edges: nothing sharp against film or hands
foot_ch   = 0.8;    // bed-edge chamfer: elephant-foot relief + soft underside

/* [Ribs - one centred on every finger, half ribs on the end fingers] */
rib_w     = 6;
rib_toe   = 43;     // reach along the shelf
rib_drop  = 4;      // rib top below the plate top
rib_mid   = [-20, 24]; // [y, z] in the wall frame that the concave edge passes through
rib_soft  = 1;      // rib edge rounding

/* [Zip-tie windows - wide, so they reach a hole pair whatever the spacing] */
tie_w     = 26;
tie_h     = 6;
tie_roof  = 3;      // 45-degree shoulders above the window: shortens the bridge by 2x this
tie_z     = 30;     // height midway between the two windows
tie_dz    = 15;     // window centre-to-centre; the web between them carries the ties
tie_r     = 2;      // window corner radius

/* [Coupon] */
coupon_necks = [2.6, 3.3, 4.0]; // left to right; the clipped corner marks the first

/* [Panel + zip tie + bag - assembly and collision ghosts only] */
hole_d    = 10;     // measured
mesh_p    = 14;     // hole spacing: read off a photo, NOT measured (12-20 all mount)
sheet_t   = 2;      // guess
strips    = 2;
strip_gap = 1;
strap_w   = 4.8;    // 200 mm tie
strap_t   = 1.2;
bag_neck  = 4.4;    // bunched corner
bag_drop  = 320;    // drawn length only; real bags hang ~800

// --- derived (mm) ---
lap     = CADA_LAP;
width   = slots * step;
bury    = 2;                                 // union overlap; deeper than soft_r
rib_top = tall - rib_drop;
function slot_x(i, n = slots) = (i - (n - 1) / 2) * step;
// Windows sit behind slots, one bay in from the ends once there is room.
tie_bays = slots >= 5 ? [1, slots - 2] : [0, slots - 1];
function to_print(p) = zrot(tilt, p = p);    // wall [y, z] -> print [y, z]
function to_wall(p)  = zrot(-tilt, p = p);
finger_tip = step - mouth;

// The lips and the eye are tangent circles, so `neck` is exact by construction.
function lip_c(nk) = let (x = nk / 2 + lip_r)
    [x, -eye_y - sqrt((eye_d / 2 + lip_r)^2 - x^2)];
throat_y = lip_c(neck).y;

assert(slots >= 2, "need at least two slots");
assert(neck > 0 && max(concat([neck], coupon_necks)) < eye_d - 1, "throat is not narrower than the eye: nothing clicks");
assert(mouth >= neck + 8, "V too narrow to find with a bunched corner");
assert(finger_tip >= 2 * tip_r + 2, "fingertips too thin: raise step or lower mouth");
assert(finger_tip / 2 >= 1.7 * tip_r, "end fingertip cannot take tip_r");
assert(reach + throat_y >= 15, "V too shallow in front of the throat");
assert(step - rib_w - tie_w >= 2, "tie window runs into the ribs");
assert(tie_dz - tie_h - tie_roof >= 4, "web between the tie windows < 4 mm");
assert(tall - (tie_z + tie_dz / 2 + tie_h / 2 + tie_roof) >= 4, "plate above the tie windows < 4 mm");
assert(rib_toe <= reach - 4, "rib toe overruns the fingertip");
assert(eye_y - eye_d / 2 - soft_r >= plate_t + thick * sin(tilt) + cove_r, "eye cuts into the junction cove");
assert(soft_r + foot_ch < thick, "edge rounding eats the whole shelf");
assert(soft_r < bury, "rib and cove roots must reach below the edge rounding");
assert_fits_bed([width, reach + 1, thick + tall]);

echo(str("strip ", width, " mm wide; throat ", neck, " mm; tie windows at x = ",
         [for (b = tie_bays) slot_x(b)]));

// ---------------------------------------------------------------------
// shelf (print frame)
// ---------------------------------------------------------------------
// Right half of one slot, from the back of the eye out to the mouth corner.
function half_slot(nk) =
    let (
        e  = [0, -eye_y],
        c  = lip_c(nk),
        m  = [mouth / 2, -reach],
        a  = atan2(c.y - e.y, c.x - e.x),               // eye centre -> lip centre
        d  = m - c,
        v  = atan2(d.x, -d.y) + asin(lip_r / norm(d)),  // V half-angle, tangent to the lip
        lip = arc(cp = c, r = lip_r, angle = [a + 180, 180 + v], n = 14)
    )
    concat(arc(cp = e, r = eye_d / 2, angle = [90, a], n = 24), slice(lip, 1), [m]);

function slot_path(nk) =
    let (h = half_slot(nk))
    concat(reverse(xflip(h)), slice(h, 1));

// Whole shelf outline as one path; only the front corners are rounded.
function shelf_path(necks, y_back) =
    let (
        n = len(necks), w = n * step,
        cuts = [for (i = idx(necks)) right(slot_x(i, n), p = slot_path(necks[i]))],
        pts = concat([[-w / 2, y_back], [-w / 2, -reach]], flatten(cuts),
                     [[w / 2, -reach], [w / 2, y_back]])
    )
    round_corners(pts, method = "circle",
                  radius = [for (p = pts) p.y == -reach ? tip_r : 0]);

module shelf(path)
    offset_sweep(path, height = thick, check_valid = false,
                 bottom = os_chamfer(width = foot_ch), top = os_circle(r = soft_r, steps = 8));

// ---------------------------------------------------------------------
// back plate + ribs (drawn in the wall frame's [y, z], extruded along x)
// ---------------------------------------------------------------------
module along_x(w) { rotate([90, 0, 90]) linear_extrude(w, center = true) children(); }

module back_plate() {
    r = soft_r;
    along_x(width) polygon(concat(
        [[lap, bury], [lap, tall]],
        [for (a = [90 : 10 : 180]) [-plate_t + r + r * cos(a), tall - r + r * sin(a)]],
        [[-plate_t, bury]]));
}

// Print-frame cove between the leaning plate and the shelf top.
module junction_cove() {
    up2 = [-sin(tilt), cos(tilt)];                // up the plate
    into = [cos(tilt), sin(tilt)];                // into the plate
    // where the plate's front face meets the shelf top
    front = to_print([-plate_t, 0]);
    k  = front + up2 * (thick - front.y) / up2.y;
    t  = cove_r / tan((90 - tilt) / 2);           // corner -> tangent points
    c  = k + [-t, cove_r];
    a0 = 270; a1 = 360 + tilt;
    along_x(width) polygon(concat(
        [for (i = [0 : 10]) c + cove_r * [cos(a0 + (a1 - a0) * i / 10), sin(a0 + (a1 - a0) * i / 10)]],
        [k + t * up2 + bury * into, k + bury * into + [0, -bury], k + [-t, -bury]]));
}

// Concave free edge, blending into the shelf: a steep foot would peel the layers.
function rib_path() =
    let (
        toe  = to_wall([-rib_toe, thick + 0.4]),
        head = [-plate_t, rib_top],
        edge = arc(n = 32, points = [head, rib_mid, toe])
    )
    concat(edge, [to_wall([-rib_toe, thick - bury]), to_wall([-plate_t, thick - bury]), [-1, rib_top]]);

// side: 0 = full rib centred on x = 0, +/-1 = half rib filling x = 0 toward -side
module rib(side = 0) {
    p = ccw_polygon(rib_path());
    os = os_circle(r = rib_soft, steps = 5);
    rotate([90, 0, 90])
        if (side == 0) down(rib_w / 2) offset_sweep(p, height = rib_w, top = os, bottom = os);
        else if (side > 0) down(rib_w / 2) offset_sweep(p, height = rib_w / 2, bottom = os);
        else offset_sweep(p, height = rib_w / 2, top = os);
}

module tie_window2d()
    offset(r = tie_r) offset(delta = -tie_r)
        polygon([[-tie_w / 2, -tie_h / 2], [tie_w / 2, -tie_h / 2], [tie_w / 2, tie_h / 2],
                 [tie_w / 2 - tie_roof, tie_h / 2 + tie_roof],
                 [-tie_w / 2 + tie_roof, tie_h / 2 + tie_roof], [-tie_w / 2, tie_h / 2]]);

module comb() {
    difference() {
        union() {
            shelf(shelf_path([for (i = [1 : slots]) neck], y_back = 10));
            junction_cove();
            xrot(tilt) {
                back_plate();
                for (i = [0 : slots - 2]) right(slot_x(i) + step / 2) rib();
                for (s = [-1, 1]) right(s * width / 2) rib(side = s);
            }
        }
        xrot(tilt) {
            // One cut makes the whole panel face, so it is a single true plane.
            translate([-width, 0, -tall]) cube([2 * width, 4 * tall, 4 * tall]);
            for (b = tie_bays, s = [-1, 1])
                translate([slot_x(b), lap, tie_z + s * tie_dz / 2])
                    xrot(90) linear_extrude(plate_t + 2 * lap) tie_window2d();
            // plate top corners, and the end ribs with them
            for (s = [-1, 1])
                translate([s * (width / 2 - plate_r), lap, tall - plate_r])
                    xrot(90) linear_extrude(reach) difference() {
                        translate([s > 0 ? 0 : -plate_r - lap, 0]) square(plate_r + lap);
                        circle(r = plate_r);
                    }
        }
        // Squish on this edge would hold the strip off the panel.
        along_x(2 * width) polygon([[-foot_ch - lap, -lap], [lap, foot_ch + lap], [lap, -lap]]);
    }
}

// Flat three-throat grip test: no plate, no ribs.
module coupon() {
    w = len(coupon_necks) * step;
    difference() {
        shelf(shelf_path(coupon_necks, y_back = -5));
        translate([-w / 2, -5, -lap]) zrot(45) cube([10, 10, 3 * thick], center = true);
    }
}

// ---------------------------------------------------------------------
// ghosts (wall frame): panel face on y = 0, holes staggered 60 degrees
// ---------------------------------------------------------------------
mesh_col = mesh_p * sqrt(3);
strip_z  = mesh_p * ceil(tie_z / mesh_p) - tie_z;   // hole pairs land in the windows
function strip_x(i) = (i - (strips - 1) / 2) * (width + strip_gap);
// nearest hole column whose rows straddle the windows
function tie_col(x) = mesh_col * (round(x / mesh_col - 0.5) + 0.5);
tie_xs   = [for (i = [0 : strips - 1], b = tie_bays) strip_x(i) + slot_x(b)];
tie_half = constrain(mesh_p / 2, (tie_dz - tie_h) / 2 + strap_t, (tie_dz + tie_h) / 2 - strap_t);

if (part == "assembly" || part == "collide") {
    assert(abs(mesh_p / 2 - tie_half) <= hole_d / 2 - strap_t, "no hole pair lines up with the tie windows");
    for (x = tie_xs)
        assert(abs(tie_col(x) - x) <= tie_play + (hole_d - strap_w) / 2,
               "tie window misses the hole column: shift the strip sideways");
}

// Strap on the hole's axis where the window allows, else pulled over inside the
// hole; 0.6 keeps it off the window's corner radius.
tie_play = (tie_w - strap_w) / 2 - 0.6;
function tie_x(x) = x + constrain(tie_col(x) - x, -tie_play, tie_play);

module panel() {
    w = strips * (width + strip_gap) + 60;
    h = 22 * mesh_p;
    nx = ceil(w / mesh_col / 2); nz = ceil(h / mesh_p / 2);
    color("#a9b0b6") translate([0, sheet_t, 0]) xrot(90) linear_extrude(sheet_t)
        difference() {
            rect([w, h], rounding = 4);
            for (i = [-nx : nx], j = [-nz : nz], o = [0, 0.5])
                translate([(i + o) * mesh_col, (j + o) * mesh_p]) circle(d = hole_d, $fn = 24);
        }
}

module zip_tie(slack = 0) {
    d = plate_t + sheet_t + 2 * slack;
    color("#f4f4f0") {
        translate([-strap_w / 2, 0, 0]) rotate([90, 0, 90]) linear_extrude(strap_w)
            translate([(sheet_t - plate_t) / 2, 0]) difference() {
                rect([d + 2 * strap_t, 2 * tie_half + strap_t], rounding = 2);
                rect([d, 2 * tie_half - strap_t], rounding = 0.8);
            }
        translate([0, -plate_t - slack - 0.4, 0]) xrot(90) linear_extrude(5) rect([7.5, 8], rounding = 1.2);
    }
}

// Bunched film drawn as a rigid fluted drape; origin in the eye, mid-shelf.
module bag() {
    function ring(w, d, a, y, z) = [for (t = [0 : 6 : 354])
        [w / 2 * (1 + a * cos(5 * t)) * cos(t), y + d / 2 * (1 + a * cos(5 * t)) * sin(t), z]];
    n = bag_neck;
    color("#d9ecf7", 0.55) skin([
        ring(28, 52, 0.14, -19, -bag_drop), ring(27, 50, 0.1, -19, -bag_drop * 0.6),
        ring(21, 32, 0.1, -8, -bag_drop * 0.25), ring(n, n, 0, 0, -12), ring(n, n, 0, 0, 6),
        ring(17, 9, 0.1, -1, 24), ring(26, 10, 0.18, -1, 50)], slices = 6);
}

module at_strips() { for (i = [0 : strips - 1]) translate([strip_x(i), 0, strip_z]) children(); }
module ties(slack = 0)
    for (x = tie_xs) translate([tie_x(x), 0, strip_z + tie_z]) zip_tie(slack);
module bags(every = 1) {
    eye = to_wall([-eye_y, thick / 2]);
    at_strips() for (i = [0 : every : slots - 1]) translate([slot_x(i), eye.x, eye.y]) bag();
}

if (part == "comb") comb();
else if (part == "coupon") coupon();
else if (part == "collide") {
    // must render EMPTY: strips vs panel, ties and hanging bags. The panel
    // sits 0.05 back and the straps get 0.05 slack, so resting contact
    // doesn't register as a zero-volume sheet.
    intersection() {
        at_strips() xrot(-tilt) comb();
        union() {
            translate([0, 0.05, 0]) panel();
            ties(slack = 0.05);
            bags();
        }
    }
}
else if (part == "assembly") {
    panel();
    color("#1f86ff") at_strips() xrot(-tilt) comb();
    ties();
    bags(every = 2);
}
else assert(false, str("unknown part: ", part));
