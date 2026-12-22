//////////////////////////////////////////////////////////////////////
// LibFile: fdm.scad
//   Shared FDM printability helpers for CADastrophe projects:
//   45-degree staircase elephant-foot relief, truncated teardrops for
//   horizontal bores, bed-rim countersinks, and bed-plane clipping.
// Includes:
//   include <cadastrophe/fdm.scad>
//////////////////////////////////////////////////////////////////////

// Constant: CADA_LAP
// Synopsis: Default union overlap and subtraction over-extension (mm).
CADA_LAP = 1;

// Constant: CADA_EPS
// Synopsis: Small epsilon to eliminate coincident faces during booleans (mm).
CADA_EPS = 0.02;

// Module: foot_relief()
// Synopsis: Cuts a 45-degree staircase elephant-foot relief at z=0 around a 2D outline.
// Usage:
//   tag("remove") foot_relief([chamfer], [steps], [lap], [eps]) OUTLINE_2D;
// Description:
//   A straight rebate leaves an overhanging ledge after the first layers.
//   Three 0.2 mm steps slice identically to a true 45-degree chamfer at
//   0.2 mm layer height with zero overhang.
// Arguments:
//   chamfer = Total relief width and height (mm). Default: 0.6
//   steps = Number of staircase layers. Default: 3
//   lap = Outer cut over-extension past the outline (mm). Default: CADA_LAP
//   eps = Small Z epsilon to avoid coincident faces (mm). Default: CADA_EPS
module foot_relief(chamfer = 0.6, steps = 3, lap = CADA_LAP, eps = CADA_EPS) {
    assert(chamfer > 0, "foot_relief: chamfer must be positive");
    assert(steps >= 1, "foot_relief: steps must be >= 1");
    for (i = [0 : steps - 1])
        translate([0, 0, -eps + i * chamfer / steps])
            linear_extrude(chamfer / steps + 2 * eps)
                difference() {
                    offset(delta = lap) children();
                    offset(delta = -chamfer * (steps - i) / steps) children();
                }
}

// Module: teardrop2d()
// Synopsis: 2D teardrop profile pointing toward +X with a truncated flat apex.
// Usage:
//   teardrop2d(d, [cap]);
// Description:
//   Replaces a round horizontal bore with 45-degree upper flanks and a short
//   bridged cap so the bore prints cleanly without drooping or support.
// Arguments:
//   d = Nominal bore diameter (mm).
//   cap = Apex truncation above the circle radius (mm). Default: 0.9
module teardrop2d(d, cap = 0.9) {
    assert(d > 0, "teardrop2d: diameter must be positive");
    r = d / 2;
    t = r / sqrt(2);
    cap_x = r + cap;
    cap_w = max(0, r * sqrt(2) - cap_x);
    union() {
        circle(d = d);
        if (cap > 0)
            polygon([[t, t], [cap_x, cap_w], [cap_x, -cap_w], [t, -t]]);
    }
}

// Module: teardrop_hole()
// Synopsis: Extruded teardrop bore cutout pointing toward +X.
// Usage:
//   teardrop_hole(d, h, [cap], [center]);
// Description:
//   Linear-extrudes teardrop2d() to bore sag-free horizontal holes (orient
//   so +X faces +Z in print orientation).
// Arguments:
//   d = Nominal bore diameter (mm).
//   h = Cutout length along extrusion axis (mm).
//   cap = Apex truncation above the circle radius (mm). Default: 0.9
//   center = Center extrusion vertically when true. Default: false
module teardrop_hole(d, h, cap = 0.9, center = false) {
    linear_extrude(height = h, center = center)
        teardrop2d(d = d, cap = cap);
}

// Module: bed_bore_countersink()
// Synopsis: Conical rim relief at z=0 so first-layer squish cannot bind a vertical bore.
// Usage:
//   bed_bore_countersink(d, [chamfer], [eps]);
// Arguments:
//   d = Nominal vertical bore diameter (mm).
//   chamfer = Radial and vertical chamfer depth (mm). Default: 0.6
//   eps = Lower over-cut epsilon below z=0 (mm). Default: CADA_EPS
module bed_bore_countersink(d, chamfer = 0.6, eps = CADA_EPS) {
    assert(d > 0, "bed_bore_countersink: diameter must be positive");
    translate([0, 0, -eps])
        cylinder(d1 = d + 2 * (chamfer + eps), d2 = d, h = chamfer + eps);
}

// Module: bed_clip()
// Synopsis: Clips child geometry to the z >= 0 half-space so nothing pokes below the bed.
// Usage:
//   bed_clip([size]) CHILDREN;
// Arguments:
//   size = Half-space bounding cube edge length (mm). Default: 1000
module bed_clip(size = 1000) {
    intersection() {
        children();
        translate([-size / 2, -size / 2, 0])
            cube([size, size, size]);
    }
}
