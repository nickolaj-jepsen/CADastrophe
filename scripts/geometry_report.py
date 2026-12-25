#!/usr/bin/env python3
"""Geometry and printability report for an STL (or any trimesh-loadable mesh).

Reports bounding-box extents and bounds (mm), watertight/manifold status,
winding consistency, Euler number, volume (mm^3), estimated mass (g),
surface area (mm^2), triangle count, disconnected bodies/shells (with a
per-body breakdown when >1), bed contact at z_min, bed stability,
overhang/bridge/unsupported-ceiling areas, and optional raycast wall thickness.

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
import re
import sys
from collections import defaultdict

import numpy as np
import trimesh

_MATERIAL_DENSITIES = (
    ("pla", 1.24, "PLA"),
    ("petg", 1.27, "PETG"),
    ("asa", 1.07, "ASA"),
    ("abs", 1.04, "ABS"),
    ("tpu", 1.21, "TPU"),
    ("nylon", 1.14, "PA"),
    ("pa", 1.14, "PA"),
    ("pc", 1.20, "PC"),
)


def material_density(material):
    """Return (density_g_cm3, short_label) for a free-text material string."""
    if material:
        primary = material.split("(", 1)[0].split(" or ", 1)[0].strip().lower()
        for candidate in (primary, material.lower()):
            for key, density, label in _MATERIAL_DENSITIES:
                if re.search(rf"\b{key}\b", candidate):
                    return density, label
    return 1.27, "PETG"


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


def _connected_face_components(mesh, face_mask):
    """Group faces where face_mask is True into connected components via shared edges."""
    indices = np.nonzero(face_mask)[0]
    if len(indices) == 0:
        return []
    parent = {int(f): int(f) for f in indices}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb

    adj = mesh.face_adjacency
    if len(adj) > 0:
        both = face_mask[adj[:, 0]] & face_mask[adj[:, 1]]
        for f1, f2 in adj[both]:
            union(int(f1), int(f2))

    groups = defaultdict(list)
    for f in indices:
        fi = int(f)
        groups[find(fi)].append(fi)
    return [np.array(g, dtype=np.int64) for g in groups.values()]


def _min_point_to_segments_dist(pts, seg_a, seg_b):
    """Minimum 2D Euclidean distance from each point in pts (N,2) to any segment (M,2)."""
    if len(seg_a) == 0:
        return np.full(len(pts), np.inf, dtype=np.float64)
    ab = seg_b - seg_a  # (M, 2)
    ab_len2 = np.sum(ab * ab, axis=1)  # (M,)
    ab_len2_safe = np.where(ab_len2 > 1e-12, ab_len2, 1.0)
    # Chunked broadcast to stay memory-safe on dense curved ceilings.
    min_d = np.full(len(pts), np.inf, dtype=np.float64)
    chunk = 256
    for i in range(0, len(pts), chunk):
        p = pts[i : i + chunk, None, :]  # (C, 1, 2)
        ap = p - seg_a[None, :, :]  # (C, M, 2)
        t = np.sum(ap * ab[None, :, :], axis=2) / ab_len2_safe[None, :]
        t = np.clip(t, 0.0, 1.0)
        proj = seg_a[None, :, :] + t[:, :, None] * ab[None, :, :]
        d = np.linalg.norm(p - proj, axis=2)
        min_d[i : i + chunk] = np.min(d, axis=1)
    return min_d


def _is_bridge_patch(mesh, patch_faces, edge_to_faces, max_bridge_span_mm):
    """Return True if a horizontal ceiling patch is supported on opposing sides within span."""
    verts = mesh.vertices
    faces = mesh.faces
    patch_set = set(int(f) for f in patch_faces)
    patch_z = float(np.median(mesh.triangles_center[patch_faces, 2]))

    # Count undirected edges inside this patch to isolate boundary edges.
    patch_edge_info = {}
    for fi in patch_faces:
        tri = faces[fi]
        for a, b, opp in ((int(tri[0]), int(tri[1]), int(tri[2])),
                          (int(tri[1]), int(tri[2]), int(tri[0])),
                          (int(tri[2]), int(tri[0]), int(tri[1]))):
            ek = (a, b) if a < b else (b, a)
            if ek in patch_edge_info:
                patch_edge_info[ek] = None  # interior edge
            else:
                patch_edge_info[ek] = (int(fi), opp)

    sup_normals = []
    sup_a = []
    sup_b = []
    for (u, v), info in patch_edge_info.items():
        if info is None:
            continue
        _fi, opp = info
        # Check if any adjacent non-patch face sharing (u, v) drops strictly below patch_z.
        supported = False
        for nf in edge_to_faces.get((u, v), ()):
            if nf in patch_set:
                continue
            ntri = faces[nf]
            for w in ntri:
                wi = int(w)
                if wi != u and wi != v:
                    if float(verts[wi, 2]) < patch_z - 0.1:
                        supported = True
                    break
            if supported:
                break
        if not supported:
            continue

        pu = verts[u, :2]
        pv = verts[v, :2]
        po = verts[opp, :2]
        ev = pv - pu
        elen = float(np.linalg.norm(ev))
        if elen < 1e-6:
            continue
        # Outward XY normal perpendicular to edge (u, v), pointing away from opp.
        n = np.array([-ev[1], ev[0]], dtype=np.float64) / elen
        if float(np.dot(n, po - pu)) > 0.0:
            n = -n
        sup_normals.append(n)
        sup_a.append(pu)
        sup_b.append(pv)

    if len(sup_normals) < 2:
        return False

    # Require at least two supported boundary edges with roughly opposing outward normals.
    has_opposing = False
    for i in range(len(sup_normals)):
        for j in range(i + 1, len(sup_normals)):
            if float(np.dot(sup_normals[i], sup_normals[j])) < -0.5:
                has_opposing = True
                break
        if has_opposing:
            break
    if not has_opposing:
        return False

    patch_vert_ids = np.unique(faces[patch_faces])
    pts_xy = verts[patch_vert_ids, :2]

    # Narrowest extent via PCA minor axis must fit within max_bridge_span_mm.
    if len(pts_xy) >= 2:
        centered = pts_xy - np.mean(pts_xy, axis=0)
        cov = centered.T @ centered
        _, eigvecs = np.linalg.eigh(cov)
        minor_axis = eigvecs[:, 0]
        proj = centered @ minor_axis
        narrow_span = float(np.max(proj) - np.min(proj))
        if narrow_span > max_bridge_span_mm + 1e-3:
            return False

    # Every ceiling vertex must be within half-span (with small margin) of a supported edge
    # so a large cantilevered wing attached to a bridge is not misclassified.
    seg_a = np.asarray(sup_a, dtype=np.float64)
    seg_b = np.asarray(sup_b, dtype=np.float64)
    dists = _min_point_to_segments_dist(pts_xy, seg_a, seg_b)
    return bool(float(np.max(dists)) <= max_bridge_span_mm * 0.55 + 1e-3)


def classify_ceiling_faces(mesh, overhang_deg=45.0, z_tol=0.05, max_bridge_span_mm=25.0):
    """Return boolean face masks (overhang_mask, bridge_mask, unsupported_ceiling_mask)."""
    z_min = float(mesh.bounds[0][2])
    z_thresh = -math.sin(math.radians(overhang_deg)) - 1e-4

    centroids_z = mesh.triangles_center[:, 2]
    above_bed = centroids_z > z_min + max(z_tol, 0.15)
    normals_z = mesh.face_normals[:, 2]

    overhang_mask = above_bed & (normals_z < z_thresh)
    ceiling_mask = above_bed & (normals_z < -0.95)
    bridge_mask = np.zeros(len(mesh.faces), dtype=bool)
    unsupported_mask = np.zeros(len(mesh.faces), dtype=bool)

    if not np.any(ceiling_mask):
        return overhang_mask, bridge_mask, unsupported_mask

    # Build edge->faces map only for edges touching at least one ceiling face.
    faces = mesh.faces
    ceiling_edges = set()
    for fi in np.nonzero(ceiling_mask)[0]:
        tri = faces[fi]
        for a, b in ((int(tri[0]), int(tri[1])), (int(tri[1]), int(tri[2])), (int(tri[2]), int(tri[0]))):
            ceiling_edges.add((a, b) if a < b else (b, a))

    edge_to_faces = defaultdict(list)
    for fi, tri in enumerate(faces):
        t0, t1, t2 = int(tri[0]), int(tri[1]), int(tri[2])
        for a, b in ((t0, t1), (t1, t2), (t2, t0)):
            ek = (a, b) if a < b else (b, a)
            if ek in ceiling_edges:
                edge_to_faces[ek].append(fi)

    for comp in _connected_face_components(mesh, ceiling_mask):
        if _is_bridge_patch(mesh, comp, edge_to_faces, max_bridge_span_mm=max_bridge_span_mm):
            bridge_mask[comp] = True
        else:
            unsupported_mask[comp] = True

    return overhang_mask, bridge_mask, unsupported_mask


def compute_overhangs(mesh, overhang_deg=45.0, z_tol=0.05, max_bridge_span_mm=25.0):
    """Detect downward-facing overhangs, printable bridges, and unsupported ceilings."""
    overhang_mask, bridge_mask, unsupported_mask = classify_ceiling_faces(
        mesh, overhang_deg=overhang_deg, z_tol=z_tol, max_bridge_span_mm=max_bridge_span_mm
    )
    ceiling_mask = bridge_mask | unsupported_mask
    centroids_z = mesh.triangles_center[:, 2]

    areas = mesh.area_faces
    overhang_area = float(np.sum(areas[overhang_mask]))
    ceiling_area = float(np.sum(areas[ceiling_mask]))
    bridge_area = float(np.sum(areas[bridge_mask]))
    unsupported_area = float(np.sum(areas[unsupported_mask]))

    levels = defaultdict(lambda: [0.0, 0.0, 0.0])
    for idx in np.nonzero(overhang_mask)[0]:
        zl = round(float(centroids_z[idx]), 1)
        a = float(areas[idx])
        levels[zl][0] += a
        if ceiling_mask[idx]:
            levels[zl][1] += a
        if unsupported_mask[idx]:
            levels[zl][2] += a

    z_levels = [
        {
            "z_mm": zl,
            "area_mm2": round(vals[0], 2),
            "ceiling_area_mm2": round(vals[1], 2),
            "unsupported_ceiling_area_mm2": round(vals[2], 2),
        }
        for zl, vals in levels.items()
    ]
    z_levels.sort(key=lambda d: (-d["area_mm2"], d["z_mm"]))

    return {
        "threshold_deg": float(overhang_deg),
        "max_bridge_span_mm": float(max_bridge_span_mm),
        "area_mm2": overhang_area,
        "ceiling_area_mm2": ceiling_area,
        "bridge_area_mm2": bridge_area,
        "unsupported_ceiling_area_mm2": unsupported_area,
        "face_count": int(np.sum(overhang_mask)),
        "ceiling_face_count": int(np.sum(ceiling_mask)),
        "bridge_face_count": int(np.sum(bridge_mask)),
        "unsupported_ceiling_face_count": int(np.sum(unsupported_mask)),
        "z_levels_mm": z_levels[:8],
    }


def compute_bed_stability(mesh, bed_contact, z_tol=0.05):
    """Estimate whether the mesh center of mass projects inside its bed-contact convex hull."""
    z_min = float(mesh.bounds[0][2])
    tri_z = mesh.vertices[mesh.faces, 2]
    on_bed = np.all(tri_z <= z_min + z_tol, axis=1) & (mesh.face_normals[:, 2] < -0.9)

    if mesh.is_watertight and abs(float(mesh.volume)) > 1e-9:
        com = np.asarray(mesh.center_mass, dtype=np.float64)
    else:
        com = np.asarray(mesh.centroid, dtype=np.float64)
    com_xy = com[:2]

    bed_faces = mesh.faces[on_bed]
    if len(bed_faces) == 0:
        bed_xy = np.empty((0, 2), dtype=np.float64)
    else:
        bed_vert_ids = np.unique(bed_faces)
        bed_xy = mesh.vertices[bed_vert_ids, :2]

    com_over_bed_hull = False
    hull_margin_mm = -1.0
    if len(bed_xy) >= 3:
        try:
            from scipy.spatial import ConvexHull, QhullError

            try:
                hull = ConvexHull(bed_xy)
                # hull.equations rows are [a, b, c] with a*x + b*y + c <= 0 inside.
                signed_dists = hull.equations[:, :2] @ com_xy + hull.equations[:, 2]
                hull_margin_mm = float(-np.max(signed_dists))
                com_over_bed_hull = bool(hull_margin_mm >= -1e-6)
            except QhullError:
                com_over_bed_hull = False
                hull_margin_mm = -1.0
        except ImportError:
            # Fallback to bounding-box containment if scipy is unavailable.
            lo = bed_xy.min(axis=0)
            hi = bed_xy.max(axis=0)
            margins = np.concatenate([com_xy - lo, hi - com_xy])
            hull_margin_mm = float(np.min(margins))
            com_over_bed_hull = bool(hull_margin_mm >= -1e-6)

    if len(bed_xy) > 0:
        bed_span = np.ptp(bed_xy, axis=0)
        min_base = float(min(bed_span[0], bed_span[1]))
        ratio = float(mesh.extents[2] / min_base) if min_base > 1e-6 else float("inf")
    else:
        ratio = float("inf")

    return {
        "com_mm": {"x": round(float(com[0]), 3), "y": round(float(com[1]), 3), "z": round(float(com[2]), 3)},
        "com_over_bed_hull": com_over_bed_hull,
        "hull_margin_mm": round(hull_margin_mm, 3),
        "height_to_base_ratio": round(ratio, 2) if math.isfinite(ratio) else None,
        "stable": bool(com_over_bed_hull and bed_contact["contact_area_mm2"] > 0.0),
    }


def compute_min_wall_thickness(mesh, threshold_mm=0.8, max_samples=400):
    """Estimate thin wall thickness by raycasting inward along -face_normals.

    Only opposing hits (dot(n_src, n_hit) < -0.7) count, eliminating sharp-edge
    and chamfer false positives.
    """
    areas = mesh.area_faces
    valid = np.nonzero(areas > 1e-4)[0]
    if len(valid) == 0:
        return {
            "threshold_mm": float(threshold_mm),
            "sample_count": 0,
            "valid_hits": 0,
            "min_wall_mm": None,
            "p05_wall_mm": None,
            "thin_face_fraction": 0.0,
        }

    rng = np.random.default_rng(0)
    if len(valid) > max_samples:
        weights = areas[valid]
        weights = weights / np.sum(weights)
        sample_idx = rng.choice(valid, size=max_samples, replace=False, p=weights)
    else:
        sample_idx = valid

    # Vectorized Möller–Trumbore ray-triangle intersection (no rtree dependency).
    centroids = mesh.triangles_center[sample_idx]
    normals = mesh.face_normals[sample_idx]
    tris = mesh.triangles  # (T, 3, 3)
    v0 = tris[:, 0, :]
    e1 = tris[:, 1, :] - v0
    e2 = tris[:, 2, :] - v0
    tri_normals = mesh.face_normals
    eps = 1e-3
    t_eps = 1e-4

    distances = []
    for i, fi in enumerate(sample_idx):
        n_src = normals[i]
        orig = centroids[i] - eps * n_src
        d_vec = -n_src

        # Only opposing faces (dot < -0.7) can form the opposite side of a wall.
        dots = tri_normals @ n_src
        cand = np.nonzero(dots < -0.7)[0]
        if len(cand) == 0:
            continue
        cand = cand[cand != fi]
        if len(cand) == 0:
            continue

        ce1 = e1[cand]
        ce2 = e2[cand]
        cv0 = v0[cand]

        h = np.cross(d_vec, ce2)
        a = np.einsum("ij,ij->i", ce1, h)
        ok = np.abs(a) > 1e-8
        if not np.any(ok):
            continue

        inv_a = 1.0 / a[ok]
        s = orig - cv0[ok]
        u = inv_a * np.einsum("ij,ij->i", s, h[ok])
        ok_u = (u >= -1e-6) & (u <= 1.0 + 1e-6)
        if not np.any(ok_u):
            continue

        q = np.cross(s[ok_u], ce1[ok][ok_u])
        v = inv_a[ok_u] * (q @ d_vec)
        ok_v = (v >= -1e-6) & (u[ok_u] + v <= 1.0 + 1e-6)
        if not np.any(ok_v):
            continue

        t = inv_a[ok_u][ok_v] * np.einsum("ij,ij->i", ce2[ok][ok_u][ok_v], q[ok_v])
        pos = t > t_eps
        if np.any(pos):
            distances.append(float(np.min(t[pos])) + eps)

    distances = np.asarray(distances, dtype=np.float64)

    if len(distances) == 0:
        return {
            "threshold_mm": float(threshold_mm),
            "sample_count": int(len(sample_idx)),
            "valid_hits": 0,
            "min_wall_mm": None,
            "p05_wall_mm": None,
            "thin_face_fraction": 0.0,
        }

    return {
        "threshold_mm": float(threshold_mm),
        "sample_count": int(len(sample_idx)),
        "valid_hits": int(len(distances)),
        "min_wall_mm": round(float(np.min(distances)), 3),
        "p05_wall_mm": round(float(np.percentile(distances, 5)), 3),
        "thin_face_fraction": round(float(np.mean(distances < threshold_mm)), 4),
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


def build_body_summary(index, body, overhang_deg, z_tol, max_bridge_span_mm=25.0):
    ext = body.extents
    lo, hi = body.bounds
    bc = compute_bed_contact(body, z_tol=z_tol)
    oh = compute_overhangs(
        body, overhang_deg=overhang_deg, z_tol=z_tol, max_bridge_span_mm=max_bridge_span_mm
    )
    return {
        "index": int(index),
        "bbox_mm": {"x": float(ext[0]), "y": float(ext[1]), "z": float(ext[2])},
        "bbox_min": {"x": float(lo[0]), "y": float(lo[1]), "z": float(lo[2])},
        "bbox_max": {"x": float(hi[0]), "y": float(hi[1]), "z": float(hi[2])},
        "is_watertight": bool(body.is_watertight),
        "is_winding_consistent": bool(body.is_winding_consistent),
        "euler_number": int(body.euler_number),
        "volume_mm3": float(body.volume),
        "grounded_at_z0": bc["grounded_at_z0"],
        "below_z0": bc["below_z0"],
        "bed_contact_area_mm2": bc["contact_area_mm2"],
        "overhang_area_mm2": oh["area_mm2"],
    }


def build_report(
    mesh,
    overhang_deg=45.0,
    z_tol=0.05,
    bed_mm=None,
    material_density_val=1.27,
    material_label=None,
    material=None,
    max_bridge_span_mm=25.0,
    check_thin_walls=False,
    thin_wall_threshold_mm=0.8,
):
    ext = mesh.extents
    lo, hi = mesh.bounds
    centre = (lo + hi) / 2.0

    if material is not None and material_label is None:
        density, mat_label = material_density(material)
    else:
        density = float(material_density_val)
        mat_label = material_label or "PETG"

    parts = split_bodies(mesh)
    if parts is not None:
        bc_count = len(parts)
        bodies = (
            [
                build_body_summary(
                    i, p, overhang_deg=overhang_deg, z_tol=z_tol, max_bridge_span_mm=max_bridge_span_mm
                )
                for i, p in enumerate(parts)
            ]
            if bc_count > 1
            else []
        )
    else:
        bc_count = body_count(mesh)
        bodies = []

    volume_mm3 = float(mesh.volume)
    est_mass_g = round(volume_mm3 / 1000.0 * density, 2)
    bed_contact = compute_bed_contact(mesh, z_tol=z_tol)
    overhangs = compute_overhangs(
        mesh, overhang_deg=overhang_deg, z_tol=z_tol, max_bridge_span_mm=max_bridge_span_mm
    )
    bed_stability = compute_bed_stability(mesh, bed_contact, z_tol=z_tol)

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
        "est_mass_material": mat_label,
        "area_mm2": float(mesh.area),
        "triangle_count": int(len(mesh.faces)),
        "body_count": bc_count,
        "bed_contact": bed_contact,
        "bed_stability": bed_stability,
        "overhangs": overhangs,
        "bodies": bodies,
    }

    if check_thin_walls:
        report["thin_walls"] = compute_min_wall_thickness(mesh, threshold_mm=thin_wall_threshold_mm)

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
    expect_stable=False,
    max_overhang_area=None,
    max_unsupported_ceiling=None,
    min_wall_mm=None,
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
        for body in report.get("bodies", []):
            if not body["grounded_at_z0"]:
                state = "below bed" if body["below_z0"] else "floating above bed"
                failures.append(
                    f"body #{body['index']}: expected z_min at 0, "
                    f"got {body['bbox_min']['z']:.3f} mm ({state})"
                )

    if expect_stable:
        bs = report.get("bed_stability")
        if bs is not None and not bs["stable"]:
            failures.append(
                f"center of mass outside bed footprint (margin {bs['hull_margin_mm']:.2f} mm)"
            )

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

    if max_unsupported_ceiling is not None:
        oh = report["overhangs"]
        uc = oh.get("unsupported_ceiling_area_mm2", 0.0)
        if uc > max_unsupported_ceiling + 1e-6:
            failures.append(
                f"unsupported ceiling area {uc:.2f} mm^2 exceeds max {max_unsupported_ceiling:.2f} mm^2"
            )

    if min_wall_mm is not None:
        tw = report.get("thin_walls")
        if tw and tw["valid_hits"] > 0 and tw["p05_wall_mm"] is not None:
            if tw["p05_wall_mm"] < min_wall_mm - 1e-6:
                failures.append(
                    f"thin wall p05 {tw['p05_wall_mm']:.2f} mm "
                    f"(min {tw['min_wall_mm']:.2f} mm) below threshold {min_wall_mm:.2f} mm"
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
    bs = r.get("bed_stability")
    oh = r["overhangs"]

    lines = [
        f"Geometry report: {path}",
        "-" * 56,
        f"  Bounding box (mm)  : {b['x']:.2f} x {b['y']:.2f} x {b['z']:.2f}",
        f"  Bounds min..max    : X:[{lo['x']:.2f}..{hi['x']:.2f}]  Y:[{lo['y']:.2f}..{hi['y']:.2f}]  Z:[{lo['z']:.2f}..{hi['z']:.2f}]",
        f"  Watertight/manifold: {watert}",
        f"  Winding consistent : {r['is_winding_consistent']}",
        f"  Euler number       : {r['euler_number']}",
        f"  Volume (mm^3)      : {r['volume_mm3']:.2f}  (~{r['est_mass_g']:.2f} g {r['est_mass_material']})",
        f"  Surface area (mm^2): {r['area_mm2']:.2f}",
        f"  Triangles          : {r['triangle_count']}",
        f"  Bodies/shells      : {bc_str}",
        (
            f"  Bed contact        : {bed['contact_area_mm2']:.1f} mm^2 "
            f"({bed['contact_ratio'] * 100.0:.1f}% of XY bbox), z_min={bed['z_min']:.2f} mm"
            + (" [BELOW Z=0!]" if bed["below_z0"] else "")
        ),
    ]

    if bs is not None:
        ratio_s = f"{bs['height_to_base_ratio']:.2f}" if bs["height_to_base_ratio"] is not None else "inf"
        stab_s = "yes" if bs["stable"] else "NO [UNSTABLE: CoM outside bed footprint!]"
        lines.append(
            f"  Bed stability      : {stab_s} (margin={bs['hull_margin_mm']:.2f} mm, h/base={ratio_s})"
        )

    lines.append(
        f"  Overhangs (>{oh['threshold_deg']:.0f} deg): "
        f"{oh['area_mm2']:.1f} mm^2 ({oh['face_count']} faces), "
        f"bridges: {oh['bridge_area_mm2']:.1f} mm^2 ({oh['bridge_face_count']} faces), "
        f"unsupported ceilings: {oh['unsupported_ceiling_area_mm2']:.1f} mm^2 ({oh['unsupported_ceiling_face_count']} faces)"
    )

    if oh["z_levels_mm"]:
        lvl_str = ", ".join(
            f"z={lv['z_mm']:.1f} ({lv['area_mm2']:.0f} mm^2)" for lv in oh["z_levels_mm"][:5]
        )
        lines.append(f"    Top overhang Z   : {lvl_str}")

    if "thin_walls" in r:
        tw = r["thin_walls"]
        if tw["valid_hits"] > 0:
            lines.append(
                f"  Wall thickness     : p05={tw['p05_wall_mm']:.2f} mm, min={tw['min_wall_mm']:.2f} mm "
                f"({tw['thin_face_fraction'] * 100.0:.1f}% < {tw['threshold_mm']:.2f} mm across {tw['valid_hits']} hits)"
            )
        else:
            lines.append("  Wall thickness     : no opposing wall hits sampled")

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
    p.add_argument("--expect-z0", action="store_true", help="require z_min == 0 within --z-tol (for every body)")
    p.add_argument("--expect-stable", action="store_true", help="require CoM over bed-contact convex hull")
    p.add_argument("--max-bed", default=None, help="require mesh fits bed WxDxH mm (90 deg XY rotation allowed)")
    p.add_argument("--overhang-deg", type=float, default=45.0, help="overhang angle threshold from vertical (default: 45)")
    p.add_argument("--max-overhang-area", type=float, default=None, help="fail if overhang area exceeds MM2")
    p.add_argument("--max-bridge-span", type=float, default=25.0, help="max printable bridge span in mm (default: 25)")
    p.add_argument("--max-unsupported-ceiling", type=float, default=None, help="fail if unsupported ceiling area exceeds MM2")
    p.add_argument("--min-wall", type=float, default=None, help="fail if p05 opposing wall thickness is below MM")
    p.add_argument("--check-thin-walls", action="store_true", help="run raycast thin-wall thickness check")
    p.add_argument("--z-tol", type=float, default=0.05, help="tolerance for z=0 and bed contact detection (mm)")
    p.add_argument("--density", type=float, default=None, help="material density g/cm^3 for mass estimate")
    p.add_argument("--material", default=None, help="free-text material string (e.g. PLA, PETG or ASA)")
    args = p.parse_args(argv)

    bed_mm = None
    if args.max_bed is not None:
        try:
            bed_mm = parse_bed_mm(args.max_bed)
        except ValueError as e:
            print(f"error: invalid --max-bed: {e}", file=sys.stderr)
            return 2

    if args.density is not None:
        density_val = args.density
        mat_label = f"{args.density:.2f} g/cm^3" if not args.material else material_density(args.material)[1]
    elif args.material is not None:
        density_val, mat_label = material_density(args.material)
    else:
        density_val, mat_label = 1.27, "PETG"

    try:
        mesh = load_single_mesh(args.path)
    except Exception as e:
        if args.json:
            json.dump({"ok": False, "error": str(e), "path": args.path, "failures": [str(e)]}, sys.stdout)
            sys.stdout.write("\n")
        else:
            print(f"error: could not load {args.path!r}: {e}", file=sys.stderr)
        return 1

    run_thin_walls = bool(args.check_thin_walls or args.min_wall is not None)
    report = build_report(
        mesh,
        overhang_deg=args.overhang_deg,
        z_tol=args.z_tol,
        bed_mm=bed_mm,
        material_density_val=density_val,
        material_label=mat_label,
        max_bridge_span_mm=args.max_bridge_span,
        check_thin_walls=run_thin_walls,
        thin_wall_threshold_mm=args.min_wall if args.min_wall is not None else 0.8,
    )
    failures = evaluate_checks(
        report,
        strict=args.strict,
        expect_bodies=args.expect_bodies,
        expect_euler=args.expect_euler,
        expect_z0=args.expect_z0,
        expect_stable=args.expect_stable,
        max_overhang_area=args.max_overhang_area,
        max_unsupported_ceiling=args.max_unsupported_ceiling,
        min_wall_mm=args.min_wall,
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
