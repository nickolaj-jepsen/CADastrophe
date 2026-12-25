#!/usr/bin/env python3
"""Zero-GL software diagnostic renderer for STL meshes and 2D SVG sections.

Uses only numpy, trimesh, stdlib, and ImageMagick (`magick`) — no OpenGL, EGL,
X11, Pillow, or matplotlib needed. Works identically in sandboxes and CI.

Modes:
    mesh_diag.py MESH.stl --bed-map OUT.png [--z-tol 0.05] [--size 700x700]
    mesh_diag.py MESH.stl --heatmap OUT.png [--overhang-deg 45] [--max-bridge-span 25] [--z-tol 0.05] [--size 700x700]
    mesh_diag.py MESH.stl --view rx,ry,rz OUT.png [--size 700x700]
    mesh_diag.py SVG --section-grid OUT.png [--footer TEXT] [--size 900x900]
"""
import argparse
import math
import os
import re
import subprocess
import sys
import tempfile

import numpy as np

from geometry_report import (
    classify_ceiling_faces,
    compute_bed_contact,
    compute_overhangs,
    load_single_mesh,
)

FONT = "DejaVu-Sans"

HEX_BG = np.array([247, 248, 250], dtype=np.uint8)
HEX_GRID_MINOR = np.array([228, 232, 238], dtype=np.uint8)
HEX_GRID_MAJOR = np.array([203, 210, 220], dtype=np.uint8)
HEX_GRID_AXIS = np.array([156, 166, 180], dtype=np.uint8)
HEX_SAFE = np.array([176, 190, 197], dtype=np.float32)       # #b0bec5
HEX_SILHOUETTE = np.array([207, 216, 220], dtype=np.float32) # #cfd8dc
HEX_BED = np.array([46, 204, 113], dtype=np.float32)         # #2ecc71
HEX_OVERHANG = np.array([243, 156, 18], dtype=np.float32)    # #f39c12
HEX_BRIDGE = np.array([26, 188, 156], dtype=np.float32)      # #1abc9c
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


def _grid_steps(span_mm):
    """Choose clean (minor_mm, major_mm) grid spacing for a drawing span."""
    if span_mm <= 60:
        return 2.0, 10.0
    if span_mm <= 120:
        return 5.0, 10.0
    if span_mm <= 260:
        return 10.0, 20.0
    return 25.0, 50.0


def rot_matrix(rx_deg, ry_deg, rz_deg):
    """Orthographic camera rotation matrix matching OpenSCAD euler angles."""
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


def project_vertices_info(vertices, rot_deg, width, height, pad=0.10):
    """Rotate vertices and orthographically map them to pixel space, returning projection info."""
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
    return np.column_stack((px, py, pz)).astype(np.float32), rmat, float(scale), center


def project_vertices(vertices, rot_deg, width, height, pad=0.08):
    """Rotate vertices and orthographically map them to pixel space."""
    pts, rmat, _scale, _center = project_vertices_info(vertices, rot_deg, width, height, pad=pad)
    return pts, rmat


def shade_faces(face_colors, normals, rmat):
    n_rot = normals @ rmat.T
    nz = n_rot[:, 2]
    front = nz > 0.0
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


def _draw_xy_grid(width, height, scale, center):
    """Create background RGB canvas with minor/major millimeter grid lines and tick positions."""
    img = np.empty((height, width, 3), dtype=np.uint8)
    img[:, :] = HEX_BG

    x_min = center[0] - (width * 0.5) / scale
    x_max = center[0] + (width * 0.5) / scale
    y_min = center[1] - (height * 0.5) / scale
    y_max = center[1] + (height * 0.5) / scale
    minor, major = _grid_steps(max(x_max - x_min, y_max - y_min))

    def _draw_axis(lo, hi, is_x):
        start = math.floor(lo / minor) * minor
        ticks = []
        v = start
        # Guard against pathological spans.
        max_lines = 400
        count = 0
        while v <= hi and count < max_lines:
            count += 1
            is_zero = abs(v) < 1e-6
            is_major = abs(round(v / major) * major - v) < 1e-4
            col = HEX_GRID_AXIS if is_zero else (HEX_GRID_MAJOR if is_major else HEX_GRID_MINOR)
            if is_x:
                px = int(round((v - center[0]) * scale + width * 0.5))
                if 0 <= px < width:
                    img[:, px] = col
                    if is_major and 24 <= px <= width - 24:
                        ticks.append((px, v))
            else:
                py = int(round(-(v - center[1]) * scale + height * 0.5))
                if 0 <= py < height:
                    img[py, :] = col
                    if is_major and 20 <= py <= height - 20:
                        ticks.append((py, v))
            v += minor
        return ticks

    x_ticks = _draw_axis(x_min, x_max, True)
    y_ticks = _draw_axis(y_min, y_max, False)

    # Thin out dense tick labels so adjacent text never collides.
    def _thin_ticks(ticks, min_gap_px=44):
        out = []
        last = -10**9
        for pos, val in ticks:
            if pos - last >= min_gap_px:
                out.append((pos, val))
                last = pos
        return out

    return img, _thin_ticks(x_ticks), _thin_ticks(y_ticks), major


def render_bed_map(mesh, out_path, width=700, height=700, z_tol=0.05):
    bc = compute_bed_contact(mesh, z_tol=z_tol)
    ext = mesh.extents
    z_min = bc["z_min"]

    pts, _rmat, scale, center = project_vertices_info(mesh.vertices, (0.0, 0.0, 0.0), width, height, pad=0.10)
    bg_img, x_ticks, y_ticks, major_mm = _draw_xy_grid(width, height, scale, center)

    sil_colors = np.broadcast_to(HEX_SILHOUETTE.astype(np.uint8), (len(mesh.faces), 3)).copy()
    img, _ = rasterize_triangles(pts, mesh.faces, sil_colors, width, height, img=bg_img)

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
    header = f"BED CONTACT MAP  |  z_min={z_min:.2f} mm ({status})  |  grid={major_mm:g} mm"
    footer = (
        f"contact: {bc['contact_area_mm2']:.1f} mm^2 ({pct:.1f}% of XY bbox)  |  "
        f"bbox: X:{ext[0]:.1f} Y:{ext[1]:.1f} Z:{ext[2]:.1f} mm  |  green=bed red=<0"
    )

    tick_args = ["-font", FONT, "-pointsize", "10", "-fill", "#4a5568", "-gravity", "NorthWest"]
    for px, val in x_ticks:
        label = f"{val:g}"
        tick_args.extend(["-annotate", f"+{max(0, px - 10)}+{height - 15}", label])
    for py, val in y_ticks:
        label = f"{val:g}"
        tick_args.extend(["-annotate", f"+4+{max(0, py - 6)}", label])

    with tempfile.TemporaryDirectory() as tmp:
        ppm = os.path.join(tmp, "bed.ppm")
        write_ppm(ppm, img)
        subprocess.run(
            [
                "magick",
                ppm,
                *tick_args,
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


def render_heatmap(
    mesh, out_path, width=700, height=700, overhang_deg=45.0, z_tol=0.05, max_bridge_span_mm=25.0
):
    bc = compute_bed_contact(mesh, z_tol=z_tol)
    oh = compute_overhangs(
        mesh, overhang_deg=overhang_deg, z_tol=z_tol, max_bridge_span_mm=max_bridge_span_mm
    )
    overhang_mask, bridge_mask, unsupported_mask = classify_ceiling_faces(
        mesh, overhang_deg=overhang_deg, z_tol=z_tol, max_bridge_span_mm=max_bridge_span_mm
    )
    ext = mesh.extents
    z_min = bc["z_min"]

    n_faces = len(mesh.faces)
    colors = np.broadcast_to(HEX_SAFE, (n_faces, 3)).copy()

    tri_z = mesh.vertices[mesh.faces, 2]
    normals_z = mesh.face_normals[:, 2]
    on_bed = np.all(tri_z <= z_min + z_tol, axis=1) & (normals_z < -0.9)

    colors[on_bed] = HEX_BED
    colors[overhang_mask] = HEX_OVERHANG
    colors[bridge_mask] = HEX_BRIDGE
    colors[unsupported_mask] = HEX_CEILING

    iso_img = render_mesh_rgb(mesh, (55.0, 0.0, 25.0), width, height, colors, cull_back=True)
    bot_img = render_mesh_rgb(mesh, (125.0, 0.0, 25.0), width, height, colors, cull_back=True)

    header = (
        f"OVERHANG HEATMAP (>{overhang_deg:.0f} deg)  |  "
        f"overhang: {oh['area_mm2']:.1f} mm^2  |  "
        f"bridges: {oh['bridge_area_mm2']:.1f} mm^2  |  "
        f"ceilings: {oh['unsupported_ceiling_area_mm2']:.1f} mm^2"
    )
    lvls = ", ".join(f"z={lv['z_mm']:.1f}({lv['area_mm2']:.0f})" for lv in oh["z_levels_mm"][:4])
    footer = (
        f"green=bed({bc['contact_area_mm2']:.0f}mm^2)  orange=>{overhang_deg:.0f}deg  "
        f"cyan=bridge  red=ceiling  |  bbox: X:{ext[0]:.1f} Y:{ext[1]:.1f} Z:{ext[2]:.1f}"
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


def render_section_2d_png(svg_path, out_png, width=900, height=900, footer_text=""):
    """Rasterize an OpenSCAD 2D section SVG with a millimeter coordinate grid.

    Leaves `svg_path` untouched (clean CAD geometry) by writing an annotated
    copy into a temporary directory before rasterizing with ImageMagick.
    """
    with open(svg_path, encoding="utf-8", errors="replace") as f:
        svg_text = f.read()

    vb_match = re.search(
        r'viewBox\s*=\s*"\s*([+-]?\d*\.?\d+(?:[eE][+-]?\d+)?)\s+'
        r'([+-]?\d*\.?\d+(?:[eE][+-]?\d+)?)\s+'
        r'([+-]?\d*\.?\d+(?:[eE][+-]?\d+)?)\s+'
        r'([+-]?\d*\.?\d+(?:[eE][+-]?\d+)?)\s*"',
        svg_text,
    )

    with tempfile.TemporaryDirectory() as tmp:
        src_svg = svg_path
        if vb_match:
            min_x, min_y, vw, vh = (float(vb_match.group(i)) for i in range(1, 5))
            if vw > 1e-6 and vh > 1e-6:
                span = max(vw, vh)
                minor, major = _grid_steps(span)
                pad_l = span * 0.10
                pad_r = span * 0.05
                pad_t = span * 0.05
                pad_b = span * 0.10

                vx0 = min_x - pad_l
                vy0 = min_y - pad_t
                vww = vw + pad_l + pad_r
                vhh = vh + pad_t + pad_b

                sw_minor = span * 0.0018
                sw_major = span * 0.0030
                sw_axis = span * 0.0045
                sw_geom = span * 0.0040
                font_sz = span * 0.026

                grid_elems = [
                    f'<rect x="{vx0:.3f}" y="{vy0:.3f}" width="{vww:.3f}" height="{vhh:.3f}" fill="#f7f8fa" />'
                ]

                x = math.floor(min_x / minor) * minor
                count = 0
                while x <= min_x + vw + 1e-6 and count < 400:
                    count += 1
                    is_zero = abs(x) < 1e-6
                    is_major = abs(round(x / major) * major - x) < 1e-4
                    stroke = "#64748b" if is_zero else ("#cbd5e1" if is_major else "#e2e8f0")
                    sw = sw_axis if is_zero else (sw_major if is_major else sw_minor)
                    grid_elems.append(
                        f'<line x1="{x:.3f}" y1="{min_y:.3f}" x2="{x:.3f}" y2="{min_y + vh:.3f}" '
                        f'stroke="{stroke}" stroke-width="{sw:.4f}" />'
                    )
                    if is_major:
                        grid_elems.append(
                            f'<text x="{x:.3f}" y="{min_y + vh + font_sz * 1.15:.3f}" '
                            f'font-family="DejaVu Sans, sans-serif" font-size="{font_sz:.3f}" '
                            f'fill="#475569" text-anchor="middle">{x:g}</text>'
                        )
                    x += minor

                y = math.floor(min_y / minor) * minor
                count = 0
                while y <= min_y + vh + 1e-6 and count < 400:
                    count += 1
                    # OpenSCAD SVG uses negated Y (+Y up -> -Y in SVG).
                    y_mm = -y
                    is_zero = abs(y_mm) < 1e-6
                    is_major = abs(round(y_mm / major) * major - y_mm) < 1e-4
                    stroke = "#64748b" if is_zero else ("#cbd5e1" if is_major else "#e2e8f0")
                    sw = sw_axis if is_zero else (sw_major if is_major else sw_minor)
                    grid_elems.append(
                        f'<line x1="{min_x:.3f}" y1="{y:.3f}" x2="{min_x + vw:.3f}" y2="{y:.3f}" '
                        f'stroke="{stroke}" stroke-width="{sw:.4f}" />'
                    )
                    if is_major:
                        grid_elems.append(
                            f'<text x="{min_x - font_sz * 0.35:.3f}" y="{y + font_sz * 0.35:.3f}" '
                            f'font-family="DejaVu Sans, sans-serif" font-size="{font_sz:.3f}" '
                            f'fill="#475569" text-anchor="end">{y_mm:g}</text>'
                        )
                    y += minor

                grid_group = "<g>\n" + "\n".join(grid_elems) + "\n</g>\n"
                annotated = re.sub(
                    r'viewBox\s*=\s*"[^"]*"',
                    f'viewBox="{vx0:.3f} {vy0:.3f} {vww:.3f} {vhh:.3f}"',
                    svg_text,
                    count=1,
                )
                # Style OpenSCAD section paths cleanly.
                annotated = re.sub(
                    r'(<path\b[^>]*?)\s+stroke="[^"]*"',
                    r'\1 stroke="#0f3c5c"',
                    annotated,
                )
                annotated = re.sub(
                    r'(<path\b[^>]*?)\s+fill="[^"]*"',
                    r'\1 fill="#1d6fa5" fill-opacity="0.75"',
                    annotated,
                )
                annotated = re.sub(
                    r'(<path\b[^>]*?)\s+stroke-width="[^"]*"',
                    rf'\1 stroke-width="{sw_geom:.4f}"',
                    annotated,
                )
                # Insert grid immediately after the opening <svg ...> tag.
                annotated = re.sub(r"(<svg\b[^>]*>)", rf"\1\n{grid_group}", annotated, count=1)

                src_svg = os.path.join(tmp, "section_grid.svg")
                with open(src_svg, "w", encoding="utf-8") as wf:
                    wf.write(annotated)

        cmd = [
            "magick",
            "-density",
            "150",
            "-background",
            "#f7f8fa",
            str(src_svg),
            "-gravity",
            "center",
            "-resize",
            f"{width}x{height}",
            "-extent",
            f"{width}x{height}",
        ]
        if footer_text:
            cmd.extend([
                "-font",
                FONT,
                "-background",
                "#1e2229",
                "-fill",
                "white",
                "-pointsize",
                "14",
                "-gravity",
                "South",
                "-splice",
                "0x30",
                "-annotate",
                "+0+7",
                footer_text,
            ])
        cmd.append(str(out_png))
        proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if proc.returncode != 0:
            # Fallback to plain rasterization if SVG annotation hits an ImageMagick quirk.
            subprocess.run(
                [
                    "magick",
                    "-background",
                    "white",
                    str(svg_path),
                    "-gravity",
                    "center",
                    "-extent",
                    f"{width}x{height}",
                    str(out_png),
                ],
                check=True,
            )


def main(argv=None):
    p = argparse.ArgumentParser(description="Zero-GL diagnostic renderer for STL meshes and SVG sections.")
    p.add_argument("path", help="path to STL (or SVG for --section-grid) file")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--bed-map", metavar="OUT", help="render XY bed-contact PNG with mm grid")
    g.add_argument("--heatmap", metavar="OUT", help="render 2-panel overhang/bridge heatmap PNG")
    g.add_argument("--view", nargs=2, metavar=("ROT", "OUT"), help="render shaded view rx,ry,rz -> PNG")
    g.add_argument("--section-grid", metavar="OUT", help="render 2D section SVG -> gridded PNG")
    p.add_argument("--footer", default="", help="footer text for --section-grid")
    p.add_argument("--overhang-deg", type=float, default=45.0, help="overhang angle threshold (default: 45)")
    p.add_argument("--max-bridge-span", type=float, default=25.0, help="max printable bridge span (mm)")
    p.add_argument("--z-tol", type=float, default=0.05, help="bed contact z tolerance (mm)")
    p.add_argument("--size", default="700x700", help="panel size WxH (default: 700x700)")
    args = p.parse_args(argv)

    try:
        width, height = parse_size(args.size)
    except ValueError as e:
        print(f"error: invalid --size: {e}", file=sys.stderr)
        return 2

    if args.section_grid:
        try:
            render_section_2d_png(
                args.path, args.section_grid, width=width, height=height, footer_text=args.footer
            )
            return 0
        except Exception as e:
            print(f"error: section-grid failed: {e}", file=sys.stderr)
            return 1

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
                max_bridge_span_mm=args.max_bridge_span,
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
