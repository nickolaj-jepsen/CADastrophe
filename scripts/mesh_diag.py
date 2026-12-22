#!/usr/bin/env python3
"""Zero-GL software diagnostic renderer for STL meshes.

Uses only numpy, trimesh, stdlib, and ImageMagick (`magick`) — no OpenGL, EGL,
X11, Pillow, or matplotlib needed. Works identically in sandboxes and CI.

Modes:
    mesh_diag.py MESH.stl --bed-map OUT.png [--z-tol 0.05] [--size 700x700]
    mesh_diag.py MESH.stl --heatmap OUT.png [--overhang-deg 45] [--z-tol 0.05] [--size 700x700]
    mesh_diag.py MESH.stl --view rx,ry,rz OUT.png [--size 700x700]
"""
import argparse
import math
import os
import subprocess
import sys
import tempfile

import numpy as np

from geometry_report import compute_bed_contact, compute_overhangs, load_single_mesh

FONT = "DejaVu-Sans"

HEX_BG = np.array([247, 248, 250], dtype=np.uint8)
HEX_SAFE = np.array([176, 190, 197], dtype=np.float32)       # #b0bec5
HEX_SILHOUETTE = np.array([207, 216, 220], dtype=np.float32) # #cfd8dc
HEX_BED = np.array([46, 204, 113], dtype=np.float32)         # #2ecc71
HEX_OVERHANG = np.array([243, 156, 18], dtype=np.float32)    # #f39c12
HEX_CEILING = np.array([231, 76, 60], dtype=np.float32)      # #e74c3c


def parse_size(spec):
    cleaned = spec.lower().replace(",", "x")
    parts = [p.strip() for p in cleaned.split("x") if p.strip()]
    if len(parts) != 2:
        raise ValueError(f"expected WxH, got {spec!r}")
    w, h = int(parts[0]), int(parts[1])
    if w < 32 or h < 32:
        raise ValueError(f"image size too small: {spec!r}")
    return w, h


def parse_rot(spec):
    parts = [p.strip() for p in spec.split(",") if p.strip()]
    if len(parts) != 3:
        raise ValueError(f"expected rx,ry,rz, got {spec!r}")
    return tuple(float(p) for p in parts)


def rot_matrix(rx_deg, ry_deg, rz_deg):
    """Orthographic camera rotation matrix matching OpenSCAD euler angles.

    OpenSCAD's --camera=0,0,0,rx,ry,rz,0 places the camera along +Z looking at
    -Z after rotating the object by Rx(-rx) @ Ry(-ry) @ Rz(-rz).
    """
    ax, ay, az = math.radians(-rx_deg), math.radians(-ry_deg), math.radians(-rz_deg)
    cx, sx = math.cos(ax), math.sin(ax)
    cy, sy = math.cos(ay), math.sin(ay)
    cz, sz = math.cos(az), math.sin(az)

    rx = np.array([[1.0, 0.0, 0.0], [0.0, cx, -sx], [0.0, sx, cx]], dtype=np.float64)
    ry = np.array([[cy, 0.0, sy], [0.0, 1.0, 0.0], [-sy, 0.0, cy]], dtype=np.float64)
    rz = np.array([[cz, -sz, 0.0], [sz, cz, 0.0], [0.0, 0.0, 1.0]], dtype=np.float64)
    return rx @ ry @ rz


def rasterize_triangles(pts, faces, colors, width, height, zbuf=None, img=None):
    """Rasterize projected triangles into an RGB image and float32 z-buffer."""
    if img is None:
        img = np.empty((height, width, 3), dtype=np.uint8)
        img[:, :] = HEX_BG
    if zbuf is None:
        zbuf = np.full((height, width), -np.inf, dtype=np.float32)

    if len(faces) == 0:
        return img, zbuf

    v0 = pts[faces[:, 0]]
    v1 = pts[faces[:, 1]]
    v2 = pts[faces[:, 2]]

    x0, y0, z0 = v0[:, 0], v0[:, 1], v0[:, 2]
    x1, y1, z1 = v1[:, 0], v1[:, 1], v1[:, 2]
    x2, y2, z2 = v2[:, 0], v2[:, 1], v2[:, 2]

    denom = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
    min_xs = np.clip(np.floor(np.minimum(np.minimum(x0, x1), x2)).astype(np.int32), 0, width - 1)
    max_xs = np.clip(np.ceil(np.maximum(np.maximum(x0, x1), x2)).astype(np.int32), 0, width - 1)
    min_ys = np.clip(np.floor(np.minimum(np.minimum(y0, y1), y2)).astype(np.int32), 0, height - 1)
    max_ys = np.clip(np.ceil(np.maximum(np.maximum(y0, y1), y2)).astype(np.int32), 0, height - 1)

    for i in range(len(faces)):
        den = denom[i]
        if abs(den) < 1e-8:
            continue
        x_lo, x_hi = min_xs[i], max_xs[i]
        y_lo, y_hi = min_ys[i], max_ys[i]
        if x_hi < x_lo or y_hi < y_lo:
            continue

        # Fast path for sub-pixel / single-pixel triangles.
        if x_lo == x_hi and y_lo == y_hi:
            zc = float((z0[i] + z1[i] + z2[i]) / 3.0)
            if zc > zbuf[y_lo, x_lo]:
                zbuf[y_lo, x_lo] = zc
                img[y_lo, x_lo] = colors[i]
            continue

        inv_den = 1.0 / den
        xs = np.arange(x_lo, x_hi + 1, dtype=np.float32) + 0.5
        ys = np.arange(y_lo, y_hi + 1, dtype=np.float32) + 0.5
        gx, gy = np.meshgrid(xs, ys)

        w0 = ((y1[i] - y2[i]) * (gx - x2[i]) + (x2[i] - x1[i]) * (gy - y2[i])) * inv_den
        w1 = ((y2[i] - y0[i]) * (gx - x2[i]) + (x0[i] - x2[i]) * (gy - y2[i])) * inv_den
        w2 = 1.0 - w0 - w1

        inside = (w0 >= -1e-4) & (w1 >= -1e-4) & (w2 >= -1e-4)
        if not np.any(inside):
            continue

        zs = w0 * z0[i] + w1 * z1[i] + w2 * z2[i]
        zb_sub = zbuf[y_lo : y_hi + 1, x_lo : x_hi + 1]
        vis = inside & (zs > zb_sub)
        if np.any(vis):
            zb_sub[vis] = zs[vis]
            img[y_lo : y_hi + 1, x_lo : x_hi + 1][vis] = colors[i]

    return img, zbuf


def project_vertices(vertices, rot_deg, width, height, pad=0.08):
    """Rotate vertices and orthographically map them to pixel space."""
    rmat = rot_matrix(*rot_deg)
    v_rot = vertices @ rmat.T

    lo = v_rot[:, :2].min(axis=0)
    hi = v_rot[:, :2].max(axis=0)
    span = np.maximum(hi - lo, 1e-6)
    center = (lo + hi) * 0.5

    usable_w = width * (1.0 - 2.0 * pad)
    usable_h = height * (1.0 - 2.0 * pad)
    scale = min(usable_w / span[0], usable_h / span[1])

    px = (v_rot[:, 0] - center[0]) * scale + width * 0.5
    # Flip Y so +Y points up in image space.
    py = -(v_rot[:, 1] - center[1]) * scale + height * 0.5
    pz = v_rot[:, 2]
    return np.column_stack((px, py, pz)).astype(np.float32), rmat


def shade_faces(face_colors, normals, rmat):
    n_rot = normals @ rmat.T
    nz = n_rot[:, 2]
    front = nz > 0.0
    # Soft headlight + ambient so overhangs remain legible from underneath.
    light = 0.35 + 0.65 * np.clip(nz, 0.0, 1.0)
    shaded = np.clip(face_colors * light[:, None], 0.0, 255.0).astype(np.uint8)
    return shaded, front


def render_mesh_rgb(mesh, rot_deg, width, height, face_colors, cull_back=True, sort_painter=False):
    pts, rmat = project_vertices(mesh.vertices, rot_deg, width, height)
    shaded, front = shade_faces(face_colors, mesh.face_normals, rmat)
    faces = mesh.faces
    if cull_back:
        faces = faces[front]
        shaded = shaded[front]
    if sort_painter and len(faces) > 0:
        z_order = np.argsort(pts[faces, 2].mean(axis=1))
        faces = faces[z_order]
        shaded = shaded[z_order]
    img, _ = rasterize_triangles(pts, faces, shaded, width, height)
    return img


def write_ppm(path, img):
    h, w, _ = img.shape
    with open(path, "wb") as f:
        f.write(f"P6\n{w} {h}\n255\n".encode("ascii"))
        f.write(img.tobytes())


def render_bed_map(mesh, out_path, width=700, height=700, z_tol=0.05):
    bc = compute_bed_contact(mesh, z_tol=z_tol)
    ext = mesh.extents
    z_min = bc["z_min"]

    # Render top-down XY silhouette first, then overlay bed-contact (green) and
    # below-z0 geometry (red) directly on top so they aren't occluded by roofs.
    pts, _ = project_vertices(mesh.vertices, (0.0, 0.0, 0.0), width, height)
    sil_colors = np.broadcast_to(HEX_SILHOUETTE.astype(np.uint8), (len(mesh.faces), 3)).copy()
    img, _ = rasterize_triangles(pts, mesh.faces, sil_colors, width, height)

    tri_z = mesh.vertices[mesh.faces, 2]
    on_bed = np.all(tri_z <= z_min + z_tol, axis=1) & (mesh.face_normals[:, 2] < -0.9)
    below_z0 = np.any(tri_z < -z_tol, axis=1)

    overlay_zbuf = np.full((height, width), -np.inf, dtype=np.float32)
    if np.any(on_bed):
        bed_colors = np.broadcast_to(HEX_BED.astype(np.uint8), (int(np.sum(on_bed)), 3)).copy()
        img, overlay_zbuf = rasterize_triangles(
            pts, mesh.faces[on_bed], bed_colors, width, height, zbuf=overlay_zbuf, img=img
        )
    if np.any(below_z0):
        red_colors = np.broadcast_to(HEX_CEILING.astype(np.uint8), (int(np.sum(below_z0)), 3)).copy()
        img, _ = rasterize_triangles(
            pts, mesh.faces[below_z0], red_colors, width, height, zbuf=overlay_zbuf, img=img
        )

    pct = bc["contact_ratio"] * 100.0
    status = "BELOW Z=0!" if bc["below_z0"] else ("grounded" if bc["grounded_at_z0"] else "floating")
    header = f"BED CONTACT MAP  |  z_min={z_min:.2f} mm ({status})"
    footer = (
        f"contact: {bc['contact_area_mm2']:.1f} mm^2 ({pct:.1f}% of XY bbox)  |  "
        f"bbox: X:{ext[0]:.1f} Y:{ext[1]:.1f} Z:{ext[2]:.1f} mm  |  green=bed red=<0"
    )

    with tempfile.TemporaryDirectory() as tmp:
        ppm = os.path.join(tmp, "bed.ppm")
        write_ppm(ppm, img)
        subprocess.run(
            [
                "magick",
                ppm,
                "-font",
                FONT,
                "-background",
                "#1e2229",
                "-fill",
                "white",
                "-pointsize",
                "16",
                "-gravity",
                "North",
                "-splice",
                "0x34",
                "-annotate",
                "+0+8",
                header,
                "-pointsize",
                "13",
                "-gravity",
                "South",
                "-splice",
                "0x30",
                "-annotate",
                "+0+8",
                footer,
                out_path,
            ],
            check=True,
        )


def render_heatmap(mesh, out_path, width=700, height=700, overhang_deg=45.0, z_tol=0.05):
    bc = compute_bed_contact(mesh, z_tol=z_tol)
    oh = compute_overhangs(mesh, overhang_deg=overhang_deg, z_tol=z_tol)
    ext = mesh.extents
    z_min = bc["z_min"]

    n_faces = len(mesh.faces)
    colors = np.broadcast_to(HEX_SAFE, (n_faces, 3)).copy()

    tri_z = mesh.vertices[mesh.faces, 2]
    normals_z = mesh.face_normals[:, 2]
    centroids_z = mesh.triangles_center[:, 2]
    above_bed = centroids_z > z_min + max(z_tol, 0.15)
    on_bed = np.all(tri_z <= z_min + z_tol, axis=1) & (normals_z < -0.9)

    z_thresh = -math.sin(math.radians(overhang_deg)) - 1e-4
    overhang_mask = above_bed & (normals_z < z_thresh)
    ceiling_mask = above_bed & (normals_z < -0.95)

    colors[on_bed] = HEX_BED
    colors[overhang_mask] = HEX_OVERHANG
    colors[ceiling_mask] = HEX_CEILING

    iso_img = render_mesh_rgb(mesh, (55.0, 0.0, 25.0), width, height, colors, cull_back=True)
    bot_img = render_mesh_rgb(mesh, (125.0, 0.0, 25.0), width, height, colors, cull_back=True)

    header = (
        f"OVERHANG HEATMAP (>{overhang_deg:.0f} deg)  |  "
        f"overhang: {oh['area_mm2']:.1f} mm^2  |  ceilings: {oh['ceiling_area_mm2']:.1f} mm^2"
    )
    lvls = ", ".join(f"z={lv['z_mm']:.1f}({lv['area_mm2']:.0f})" for lv in oh["z_levels_mm"][:4])
    footer = (
        f"green=bed({bc['contact_area_mm2']:.0f}mm^2)  orange=>{overhang_deg:.0f}deg  "
        f"red=ceiling  |  bbox: X:{ext[0]:.1f} Y:{ext[1]:.1f} Z:{ext[2]:.1f}"
        + (f"  |  top Z: {lvls}" if lvls else "")
    )

    with tempfile.TemporaryDirectory() as tmp:
        p1 = os.path.join(tmp, "iso.ppm")
        p2 = os.path.join(tmp, "bot.ppm")
        write_ppm(p1, iso_img)
        write_ppm(p2, bot_img)
        subprocess.run(
            [
                "magick",
                "(",
                p1,
                "-font",
                FONT,
                "-pointsize",
                "14",
                "-fill",
                "#222222",
                "-gravity",
                "NorthWest",
                "-annotate",
                "+10+10",
                "ISO",
                ")",
                "(",
                p2,
                "-font",
                FONT,
                "-pointsize",
                "14",
                "-fill",
                "#222222",
                "-gravity",
                "NorthWest",
                "-annotate",
                "+10+10",
                "BOTTOM-ISO",
                ")",
                "+append",
                "-font",
                FONT,
                "-background",
                "#1e2229",
                "-fill",
                "white",
                "-pointsize",
                "16",
                "-gravity",
                "North",
                "-splice",
                "0x34",
                "-annotate",
                "+0+8",
                header,
                "-pointsize",
                "13",
                "-gravity",
                "South",
                "-splice",
                "0x30",
                "-annotate",
                "+0+8",
                footer,
                out_path,
            ],
            check=True,
        )


def render_view(mesh, rot_deg, out_path, width=700, height=700):
    colors = np.broadcast_to(HEX_SAFE, (len(mesh.faces), 3)).copy()
    img = render_mesh_rgb(mesh, rot_deg, width, height, colors, cull_back=True)
    with tempfile.TemporaryDirectory() as tmp:
        ppm = os.path.join(tmp, "view.ppm")
        write_ppm(ppm, img)
        subprocess.run(["magick", ppm, out_path], check=True)


def main(argv=None):
    p = argparse.ArgumentParser(description="Zero-GL diagnostic renderer for STL meshes.")
    p.add_argument("path", help="path to STL (or other mesh) file")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--bed-map", metavar="OUT", help="render XY bed-contact PNG")
    g.add_argument("--heatmap", metavar="OUT", help="render 2-panel overhang heatmap PNG")
    g.add_argument("--view", nargs=2, metavar=("ROT", "OUT"), help="render shaded view rx,ry,rz -> PNG")
    p.add_argument("--overhang-deg", type=float, default=45.0, help="overhang angle threshold (default: 45)")
    p.add_argument("--z-tol", type=float, default=0.05, help="bed contact z tolerance (mm)")
    p.add_argument("--size", default="700x700", help="panel size WxH (default: 700x700)")
    args = p.parse_args(argv)

    try:
        width, height = parse_size(args.size)
    except ValueError as e:
        print(f"error: invalid --size: {e}", file=sys.stderr)
        return 2

    try:
        mesh = load_single_mesh(args.path)
    except Exception as e:
        print(f"error: could not load {args.path!r}: {e}", file=sys.stderr)
        return 1

    try:
        if args.bed_map:
            render_bed_map(mesh, args.bed_map, width=width, height=height, z_tol=args.z_tol)
        elif args.heatmap:
            render_heatmap(
                mesh,
                args.heatmap,
                width=width,
                height=height,
                overhang_deg=args.overhang_deg,
                z_tol=args.z_tol,
            )
        else:
            rot_deg = parse_rot(args.view[0])
            render_view(mesh, rot_deg, args.view[1], width=width, height=height)
    except Exception as e:
        print(f"error: render failed: {e}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
