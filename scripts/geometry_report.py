#!/usr/bin/env python3
"""Geometry and printability report for an STL (or any trimesh-loadable mesh).

Reports bounding-box extents and bounds (mm), watertight/manifold status,
winding consistency, Euler number, volume (mm^3), estimated mass (g),
surface area (mm^2), triangle count, disconnected bodies/shells (with a
per-body breakdown when >1), bed contact at z_min, and overhang/ceiling areas.

Usage:
    geometry_report.py MESH.stl                   # human-readable report
    geometry_report.py MESH.stl --json            # machine-readable JSON
    geometry_report.py MESH.stl --bbox            # one line: "X:40.0  Y:30.0  Z:20.0"
    geometry_report.py MESH.stl --center          # one line: "cx cy cz" (bbox centre)
    geometry_report.py MESH.stl --extents-max     # one line: max bbox extent (mm)
    geometry_report.py MESH.stl --strict [checks] # exit 1 if any check fails

Exit codes:
    0  success (all requested checks passed)
    1  file could not be loaded / no usable geometry / check failure
    2  bad CLI usage
"""
import argparse
import json
import math
import sys
from collections import defaultdict

import numpy as np
import trimesh


def load_single_mesh(path):
    """Load `path` and always return a single Trimesh.

    STL normally loads as a Trimesh, but trimesh may return a Scene (multiple
    geometries). force="mesh" concatenates a Scene into one Trimesh; we keep an
    explicit fallback for safety. Raises ValueError if nothing usable loads.
    """
    obj = trimesh.load(path, force="mesh")
    if isinstance(obj, trimesh.Scene):
        geoms = [g for g in obj.geometry.values() if isinstance(g, trimesh.Trimesh)]
        if not geoms:
            raise ValueError("scene contained no triangle meshes")
        obj = trimesh.util.concatenate(geoms)
    if not isinstance(obj, trimesh.Trimesh):
        raise ValueError(f"loaded object is not a mesh: {type(obj).__name__}")
    if len(obj.faces) == 0:
        raise ValueError("mesh has no faces")
    return obj


def split_bodies(mesh):
    """Return disconnected bodies sorted by (min_x, min_y, min_z), or None."""
    try:
        parts = mesh.split(only_watertight=False)
        parts.sort(key=lambda m: (float(m.bounds[0][0]), float(m.bounds[0][1]), float(m.bounds[0][2])))
        return parts
    except Exception:
        return None


def body_count(mesh):
    """Number of disconnected bodies/shells.

    mesh.split() / mesh.body_count need a graph engine (scipy or networkx). If
    neither is installed, return None rather than crashing.
    """
    parts = split_bodies(mesh)
    if parts is not None:
        return len(parts)
    try:
        return int(mesh.body_count)
    except Exception:
        return None


def compute_bed_contact(mesh, z_tol=0.05):
    """Compute bed-contact metrics relative to the mesh's lowest Z coordinate."""
    ext = mesh.extents
    lo, hi = mesh.bounds
    z_min = float(lo[2])
    z_max = float(hi[2])

    tri_z = mesh.vertices[mesh.faces, 2]
    on_bed = np.all(tri_z <= z_min + z_tol, axis=1) & (mesh.face_normals[:, 2] < -0.9)
    contact_area = float(np.sum(mesh.area_faces[on_bed]))
    footprint = float(ext[0] * ext[1])
    ratio = (contact_area / footprint) if footprint > 0 else 0.0

    return {
        "z_min": z_min,
        "z_max": z_max,
        "grounded_at_z0": bool(abs(z_min) <= z_tol),
        "below_z0": bool(z_min < -z_tol),
        "contact_area_mm2": contact_area,
        "footprint_bbox_mm2": footprint,
        "contact_ratio": float(ratio),
    }


def compute_overhangs(mesh, overhang_deg=45.0, z_tol=0.05):
    """Detect downward-facing overhangs and near-horizontal ceilings above the bed."""
    z_min = float(mesh.bounds[0][2])
    z_thresh = -math.sin(math.radians(overhang_deg)) - 1e-4

    centroids_z = mesh.triangles_center[:, 2]
    above_bed = centroids_z > z_min + max(z_tol, 0.15)
    normals_z = mesh.face_normals[:, 2]

    overhang_mask = above_bed & (normals_z < z_thresh)
    ceiling_mask = above_bed & (normals_z < -0.95)

    areas = mesh.area_faces
    overhang_area = float(np.sum(areas[overhang_mask]))
    ceiling_area = float(np.sum(areas[ceiling_mask]))

    levels = defaultdict(lambda: [0.0, 0.0])
    overhang_indices = np.nonzero(overhang_mask)[0]
    for idx in overhang_indices:
        zl = round(float(centroids_z[idx]), 1)
        a = float(areas[idx])
        levels[zl][0] += a
        if ceiling_mask[idx]:
            levels[zl][1] += a

    z_levels = [
        {"z_mm": zl, "area_mm2": round(vals[0], 2), "ceiling_area_mm2": round(vals[1], 2)}
        for zl, vals in levels.items()
    ]
    z_levels.sort(key=lambda d: (-d["area_mm2"], d["z_mm"]))

    return {
        "threshold_deg": float(overhang_deg),
        "area_mm2": overhang_area,
        "ceiling_area_mm2": ceiling_area,
        "face_count": int(np.sum(overhang_mask)),
        "ceiling_face_count": int(np.sum(ceiling_mask)),
        "z_levels_mm": z_levels[:8],
    }


def parse_bed_mm(spec):
    """Parse 'WxDxH' (case-insensitive 'x' or ',') into a 3-float list."""
    cleaned = spec.lower().replace(",", "x")
    parts = [p.strip() for p in cleaned.split("x") if p.strip()]
    if len(parts) != 3:
        raise ValueError(f"expected WxDxH (e.g. 256x256x256), got {spec!r}")
    vals = [float(p) for p in parts]
    if any(v <= 0 for v in vals):
        raise ValueError(f"bed dimensions must be positive, got {spec!r}")
    return vals


def build_body_summary(index, body, overhang_deg, z_tol):
    ext = body.extents
    lo, hi = body.bounds
    bc = compute_bed_contact(body, z_tol=z_tol)
    oh = compute_overhangs(body, overhang_deg=overhang_deg, z_tol=z_tol)
    return {
        "index": int(index),
        "bbox_mm": {"x": float(ext[0]), "y": float(ext[1]), "z": float(ext[2])},
        "bbox_min": {"x": float(lo[0]), "y": float(lo[1]), "z": float(lo[2])},
        "bbox_max": {"x": float(hi[0]), "y": float(hi[1]), "z": float(hi[2])},
        "is_watertight": bool(body.is_watertight),
        "is_winding_consistent": bool(body.is_winding_consistent),
        "euler_number": int(body.euler_number),
        "volume_mm3": float(body.volume),
        "bed_contact_area_mm2": bc["contact_area_mm2"],
        "overhang_area_mm2": oh["area_mm2"],
    }


def build_report(mesh, overhang_deg=45.0, z_tol=0.05, bed_mm=None, material_density=1.27):
    ext = mesh.extents
    lo, hi = mesh.bounds
    centre = (lo + hi) / 2.0

    parts = split_bodies(mesh)
    if parts is not None:
        bc_count = len(parts)
        bodies = (
            [build_body_summary(i, p, overhang_deg=overhang_deg, z_tol=z_tol) for i, p in enumerate(parts)]
            if bc_count > 1
            else []
        )
    else:
        bc_count = body_count(mesh)
        bodies = []

    volume_mm3 = float(mesh.volume)
    est_mass_g = round(volume_mm3 / 1000.0 * float(material_density), 2)

    report = {
        "bbox_mm": {"x": float(ext[0]), "y": float(ext[1]), "z": float(ext[2])},
        "bbox_min": {"x": float(lo[0]), "y": float(lo[1]), "z": float(lo[2])},
        "bbox_max": {"x": float(hi[0]), "y": float(hi[1]), "z": float(hi[2])},
        "bbox_center": {"x": float(centre[0]), "y": float(centre[1]), "z": float(centre[2])},
        "is_watertight": bool(mesh.is_watertight),
        "is_winding_consistent": bool(mesh.is_winding_consistent),
        "euler_number": int(mesh.euler_number),
        "volume_mm3": volume_mm3,
        "est_mass_g": est_mass_g,
        "area_mm2": float(mesh.area),
        "triangle_count": int(len(mesh.faces)),
        "body_count": bc_count,
        "bed_contact": compute_bed_contact(mesh, z_tol=z_tol),
        "overhangs": compute_overhangs(mesh, overhang_deg=overhang_deg, z_tol=z_tol),
        "bodies": bodies,
    }

    if bed_mm is not None:
        bw, bd, bh = (float(bed_mm[0]), float(bed_mm[1]), float(bed_mm[2]))
        fits = (
            min(float(ext[0]), float(ext[1])) <= min(bw, bd) + 1e-6
            and max(float(ext[0]), float(ext[1])) <= max(bw, bd) + 1e-6
            and float(ext[2]) <= bh + 1e-6
        )
        report["bed_fit"] = {"max_mm": [bw, bd, bh], "fits": bool(fits)}

    return report


def evaluate_checks(
    report,
    strict=False,
    expect_bodies=None,
    expect_euler=None,
    expect_z0=False,
    max_overhang_area=None,
):
    """Evaluate gating checks against a report dict and return list of failure strings."""
    failures = []
    if strict:
        if not report["is_watertight"]:
            failures.append("mesh is not watertight/manifold")
        if not report["is_winding_consistent"]:
            failures.append("mesh winding is not consistent")

    if expect_bodies is not None:
        actual = report["body_count"]
        if actual is None:
            failures.append(f"expected {expect_bodies} bodies, but body_count is unavailable")
        elif actual != expect_bodies:
            failures.append(f"expected {expect_bodies} bodies, got {actual}")

    if expect_euler is not None and report["euler_number"] != expect_euler:
        failures.append(f"expected euler_number {expect_euler}, got {report['euler_number']}")

    if expect_z0:
        bc = report["bed_contact"]
        if not bc["grounded_at_z0"]:
            state = "below bed" if bc["below_z0"] else "floating above bed"
            failures.append(f"expected z_min at 0, got {bc['z_min']:.3f} mm ({state})")

    if "bed_fit" in report and not report["bed_fit"]["fits"]:
        b = report["bbox_mm"]
        mx = report["bed_fit"]["max_mm"]
        failures.append(
            f"bbox {b['x']:.1f}x{b['y']:.1f}x{b['z']:.1f} mm exceeds bed "
            f"{mx[0]:.0f}x{mx[1]:.0f}x{mx[2]:.0f} mm"
        )

    if max_overhang_area is not None:
        oh = report["overhangs"]
        if oh["area_mm2"] > max_overhang_area + 1e-6:
            failures.append(
                f"overhang area {oh['area_mm2']:.2f} mm^2 (>{oh['threshold_deg']:.0f} deg) "
                f"exceeds max {max_overhang_area:.2f} mm^2"
            )

    return failures


def human(path, r, failures):
    b = r["bbox_mm"]
    lo = r["bbox_min"]
    hi = r["bbox_max"]
    bc_n = r["body_count"]
    bc_str = "unavailable (install scipy or networkx)" if bc_n is None else str(bc_n)
    watert = "yes" if r["is_watertight"] else "NO  <-- not manifold, fix this"
    bed = r["bed_contact"]
    oh = r["overhangs"]

    lines = [
        f"Geometry report: {path}",
        "-" * 56,
        f"  Bounding box (mm)  : {b['x']:.2f} x {b['y']:.2f} x {b['z']:.2f}",
        f"  Bounds min..max    : X:[{lo['x']:.2f}..{hi['x']:.2f}]  Y:[{lo['y']:.2f}..{hi['y']:.2f}]  Z:[{lo['z']:.2f}..{hi['z']:.2f}]",
        f"  Watertight/manifold: {watert}",
        f"  Winding consistent : {r['is_winding_consistent']}",
        f"  Euler number       : {r['euler_number']}",
        f"  Volume (mm^3)      : {r['volume_mm3']:.2f}  (~{r['est_mass_g']:.2f} g PETG)",
        f"  Surface area (mm^2): {r['area_mm2']:.2f}",
        f"  Triangles          : {r['triangle_count']}",
        f"  Bodies/shells      : {bc_str}",
        (
            f"  Bed contact        : {bed['contact_area_mm2']:.1f} mm^2 "
            f"({bed['contact_ratio'] * 100.0:.1f}% of XY bbox), z_min={bed['z_min']:.2f} mm"
            + (" [BELOW Z=0!]" if bed["below_z0"] else "")
        ),
        (
            f"  Overhangs (>{oh['threshold_deg']:.0f} deg): "
            f"{oh['area_mm2']:.1f} mm^2 ({oh['face_count']} faces), "
            f"ceilings: {oh['ceiling_area_mm2']:.1f} mm^2 ({oh['ceiling_face_count']} faces)"
        ),
    ]

    if oh["z_levels_mm"]:
        lvl_str = ", ".join(
            f"z={lv['z_mm']:.1f} ({lv['area_mm2']:.0f} mm^2)" for lv in oh["z_levels_mm"][:5]
        )
        lines.append(f"    Top overhang Z   : {lvl_str}")

    if "bed_fit" in r:
        mx = r["bed_fit"]["max_mm"]
        fit_s = "yes" if r["bed_fit"]["fits"] else "NO"
        lines.append(f"  Bed fit            : {fit_s} (max {mx[0]:.0f}x{mx[1]:.0f}x{mx[2]:.0f} mm)")

    if r["bodies"]:
        lines.append("  Per-body breakdown :")
        for body in r["bodies"]:
            bb = body["bbox_mm"]
            bl = body["bbox_min"]
            wt = "yes" if body["is_watertight"] else "NO"
            lines.append(
                f"    Body #{body['index']}: {bb['x']:.1f}x{bb['y']:.1f}x{bb['z']:.1f} mm, "
                f"z_min={bl['z']:.2f}, watertight={wt}, "
                f"bed={body['bed_contact_area_mm2']:.0f} mm^2, "
                f"overhang={body['overhang_area_mm2']:.0f} mm^2"
            )

    if failures:
        lines.append("")
        lines.append("FAILED checks:")
        for f in failures:
            lines.append(f"  - {f}")

    return "\n".join(lines)


def main(argv=None):
    p = argparse.ArgumentParser(description="Report geometry and printability metrics for a mesh file.")
    p.add_argument("path", help="path to STL (or other mesh) file")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--json", action="store_true", help="emit machine-readable JSON")
    g.add_argument("--bbox", action="store_true", help="emit one bbox line for overlays")
    g.add_argument("--center", action="store_true", help="emit bbox centre 'cx cy cz'")
    g.add_argument("--extents-max", action="store_true", help="emit maximum bbox extent in mm")

    p.add_argument("--strict", "--check", dest="strict", action="store_true",
                   help="exit 1 if mesh is not watertight/winding-consistent or checks fail")
    p.add_argument("--expect-bodies", type=int, default=None, help="require exact disconnected body count")
    p.add_argument("--expect-euler", type=int, default=None, help="require exact Euler number")
    p.add_argument("--expect-z0", action="store_true", help="require z_min == 0 within --z-tol")
    p.add_argument("--max-bed", default=None, help="require mesh fits bed WxDxH mm (90 deg XY rotation allowed)")
    p.add_argument("--overhang-deg", type=float, default=45.0, help="overhang angle threshold from vertical (default: 45)")
    p.add_argument("--max-overhang-area", type=float, default=None, help="fail if overhang area exceeds MM2")
    p.add_argument("--z-tol", type=float, default=0.05, help="tolerance for z=0 and bed contact detection (mm)")
    p.add_argument("--density", type=float, default=1.27, help="material density g/cm^3 for mass estimate (default: 1.27 PETG)")
    args = p.parse_args(argv)

    bed_mm = None
    if args.max_bed is not None:
        try:
            bed_mm = parse_bed_mm(args.max_bed)
        except ValueError as e:
            print(f"error: invalid --max-bed: {e}", file=sys.stderr)
            return 2

    try:
        mesh = load_single_mesh(args.path)
    except Exception as e:
        if args.json:
            json.dump({"ok": False, "error": str(e), "path": args.path, "failures": [str(e)]}, sys.stdout)
            sys.stdout.write("\n")
        else:
            print(f"error: could not load {args.path!r}: {e}", file=sys.stderr)
        return 1

    report = build_report(
        mesh,
        overhang_deg=args.overhang_deg,
        z_tol=args.z_tol,
        bed_mm=bed_mm,
        material_density=args.density,
    )
    failures = evaluate_checks(
        report,
        strict=args.strict,
        expect_bodies=args.expect_bodies,
        expect_euler=args.expect_euler,
        expect_z0=args.expect_z0,
        max_overhang_area=args.max_overhang_area,
    )

    if args.json:
        json.dump(
            {"ok": len(failures) == 0, "path": args.path, **report, "failures": failures},
            sys.stdout,
            indent=2,
        )
        sys.stdout.write("\n")
    elif args.bbox:
        b = report["bbox_mm"]
        print(f"X:{b['x']:.1f}  Y:{b['y']:.1f}  Z:{b['z']:.1f}")
    elif args.center:
        c = report["bbox_center"]
        print(f"{c['x']:.4f} {c['y']:.4f} {c['z']:.4f}")
    elif args.extents_max:
        b = report["bbox_mm"]
        print(f"{max(b['x'], b['y'], b['z']):.4f}")
    else:
        print(human(args.path, report, failures))

    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
