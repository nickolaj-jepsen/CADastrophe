#!/usr/bin/env python3
"""Unified parallel asset pipeline for the CADastrophe Astro gallery site.

Builds (or reuses pre-built --artifacts) STL/3MF exports, renders dark studio
f3d PBR+SSAO views and supersampled OpenSCAD assembly views in parallel with
content-hash caching, and writes a manifest JSON consumed by `site/`.

Uses only Python stdlib + geometry_report + project_meta (no jinja2/markdown).
"""
import argparse
import concurrent.futures
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import zipfile
from pathlib import Path

import geometry_report
import project_meta

SITE_TITLE = "CADastrophe"
RENDER_VERSION = "fireproof-v2"
VIEWS = ("iso", "front", "top", "right")
IMG_RES = os.environ.get("SCAD_IMGSIZE", "900,900").replace("x", ",").replace("X", ",")
THUMB_RES = os.environ.get("SCAD_THUMB_IMGSIZE", "320,320").replace("x", ",").replace("X", ",")
SS_IMG_RES = os.environ.get("SCAD_SS_IMGSIZE", "2700,2700").replace("x", ",").replace("X", ",")
NAME_RE = re.compile(r"^[a-z0-9-]+$")

# `name = value;  // comment` at top level (OpenSCAD customizer style).
PARAM_RE = re.compile(r"^([A-Za-z_]\w*)\s*=\s*([^;]+);\s*(?://\s*(.*))?$")
# Group headers: customizer `/* [Group] */` or this repo's `// --- group ---`.
GROUP_RE = re.compile(r"^/\*\s*\[(.+?)\]\s*\*/$|^//\s*-+\s*(.+?)\s*-+$")
STOP_RE = re.compile(r"^(module|function)\s")

VIEW_ROT = {
    "iso": "55,0,25",
    "front": "90,0,0",
    "right": "90,0,90",
    "top": "0,0,0",
}

F3D_VIEW_ARGS = {
    "iso": ["--camera-direction=-1,1,-0.7"],
    "front": ["--camera-orthographic", "--camera-direction=0,1,0"],
    "top": ["--camera-orthographic", "--camera-direction=0,0,-1"],
    "right": ["--camera-orthographic", "--camera-direction=-1,0,0"],
}

_print_lock = threading.Lock()


def log(msg, *, err=False):
    with _print_lock:
        print(msg, file=sys.stderr if err else sys.stdout, flush=True)


def _fmt_bytes(n):
    if n < 1024:
        return f"{n} B"
    if n < 1024 * 1024:
        return f"{n / 1024:.0f} KB"
    return f"{n / (1024 * 1024):.1f} MB"


def _sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def _file_hash(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _tree_hash(paths):
    h = hashlib.sha256()
    for p in sorted(paths, key=lambda x: str(x)):
        p = Path(p)
        if not p.is_file():
            continue
        h.update(str(p.name).encode("utf-8"))
        h.update(b"\0")
        with open(p, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
        h.update(b"\0")
    return h.hexdigest()


def _project_source_hash(projdir, lib_hash, defines):
    h = hashlib.sha256()
    h.update(RENDER_VERSION.encode("utf-8"))
    h.update(b"\0")
    h.update(lib_hash.encode("utf-8"))
    h.update(b"\0")
    for d in defines:
        h.update(d.encode("utf-8"))
        h.update(b"\0")
    scad_files = sorted(projdir.rglob("*.scad"))
    h.update(_tree_hash(scad_files).encode("utf-8"))
    return h.hexdigest()


def _load_cache(outdir):
    cache_file = outdir / ".render-cache.json"
    if cache_file.is_file():
        try:
            data = json.loads(cache_file.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except (OSError, json.JSONDecodeError):
            pass
    return {}


def _save_cache(outdir, cache):
    cache_file = outdir / ".render-cache.json"
    tmp = cache_file.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(cache, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(cache_file)


def _headless_env(extra=None):
    env = dict(os.environ)
    env.pop("DISPLAY", None)
    env.pop("WAYLAND_DISPLAY", None)
    env["QT_QPA_PLATFORM"] = "offscreen"
    if extra:
        env.update(extra)
    return env


def _openscad_env():
    extra = {}
    egl = os.environ.get("F3D_EGL_VENDOR")
    if egl and not os.environ.get("__EGL_VENDOR_LIBRARY_FILENAMES"):
        extra["__EGL_VENDOR_LIBRARY_FILENAMES"] = egl
    if egl and not os.environ.get("LIBGL_ALWAYS_SOFTWARE"):
        extra["LIBGL_ALWAYS_SOFTWARE"] = "1"
    if egl and not os.environ.get("GALLIUM_DRIVER"):
        extra["GALLIUM_DRIVER"] = "llvmpipe"
    return _headless_env(extra)


def git_built_from(root):
    """Return latest commit metadata (sha, short, date) or None outside git."""
    try:
        res = subprocess.run(
            ["git", "-C", str(root), "log", "-1", "--format=%H%n%h%n%cs"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            check=True,
        )
        lines = res.stdout.strip().splitlines()
        if len(lines) == 3:
            return {"sha": lines[0], "short": lines[1], "date": lines[2]}
    except (OSError, subprocess.CalledProcessError):
        pass
    return None


def extract_params(scad_path):
    """Best-effort parameter table from the .scad header. Stops at the
    `derived` group or the first module/function: neither holds user knobs."""
    params, group = [], None
    for line in scad_path.read_text(encoding="utf-8", errors="replace").splitlines():
        s = line.strip()
        if STOP_RE.match(s):
            break
        m = GROUP_RE.match(s)
        if m:
            group = (m.group(1) or m.group(2)).strip()
            if group.lower().startswith("derived"):
                break
            continue
        m = PARAM_RE.match(s)
        if m and not m.group(1).startswith("$"):
            params.append({
                "group": group,
                "name": m.group(1),
                "value": m.group(2).strip(),
                "comment": (m.group(3) or "").strip(),
            })
    return params


_material_density = geometry_report.material_density

_PLACEHOLDER_PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\x0f\x00"
    b"\x00\x01\x01\x00\x05\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82"
)


def _ensure_placeholder_images(project_entries):
    """Write a minimal 1x1 *_iso.png where no view image exists (never overwrites)."""
    created = 0
    for projdir, meta, outdir, _cache in project_entries:
        name = projdir.name
        bases = [name] + [f"{name}-{part['name']}" for part in meta["parts"]]
        for base in bases:
            if _collect_view_images(base, outdir):
                continue
            outdir.mkdir(parents=True, exist_ok=True)
            (outdir / f"{base}_iso.png").write_bytes(_PLACEHOLDER_PNG)
            created += 1
    if created:
        log(f"wrote {created} placeholder image(s) for smoke build")


def _fmt_mass(volume_mm3, density):
    mass_g = volume_mm3 / 1000.0 * density
    return f"~{mass_g:.0f} g" if mass_g >= 10 else f"~{mass_g:.1f} g"


def mesh_stats(stl_path, material=None):
    try:
        mesh = geometry_report.load_single_mesh(str(stl_path))
    except Exception as e:
        log(f"warning: no stats for {stl_path}: {e}", err=True)
        return None
    r = geometry_report.build_report(mesh)
    b = r["bbox_mm"]
    density, mat_label = _material_density(material)
    return {
        "bbox": f"{b['x']:.1f} × {b['y']:.1f} × {b['z']:.1f} mm",
        "volume": f"{r['volume_mm3'] / 1000.0:.1f} cm³",
        "triangles": f"{r['triangle_count']:,}",
        "bodies": int(r["body_count"]),
        "watertight": bool(r["is_watertight"] and r["is_winding_consistent"]),
        "estMass": _fmt_mass(r["volume_mm3"], density),
        "estMassMaterial": mat_label,
    }


def _split_downloads(downloads):
    primary = next((d for d in downloads if d["label"] == "3MF"), None)
    secondary = [d for d in downloads if d["label"] != "3MF"]
    return {"primary": primary, "secondary": secondary}


def _iso_or_first(images):
    if not images:
        return None
    for img in images:
        if img["view"] == "iso":
            return img["src"]
    return images[0]["src"]


def _export_openscad(scad, defines, out_path, *flags):
    cmd = ["openscad", "--backend=Manifold", "--hardwarnings", "--enable=predictible-output", *flags]
    for d in defines:
        cmd.extend(["-D", d])
    cmd.extend(["-o", str(out_path), str(scad)])
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=_headless_env())
    if proc.returncode != 0 or not out_path.is_file():
        detail = (proc.stderr or proc.stdout).strip()
        raise RuntimeError(f"OpenSCAD failed for {out_path.name}:\n{detail}")


def _recompress_zip(path):
    """Deflate at level 9: about a quarter smaller than OpenSCAD's own 3MF."""
    tmp = path.with_name(f"{path.name}.tmp")
    with zipfile.ZipFile(path) as src, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as dst:
        for info in src.infolist():
            dst.writestr(info.filename, src.read(info))
    tmp.replace(path)


def _build_assembly(task, force, lib_hash):
    """Export a render_only part as a coloured 3MF for the 3D viewer. Never a download."""
    base = task["base"]
    outdir = task["outdir"]
    outdir.mkdir(parents=True, exist_ok=True)
    mf3 = outdir / f"{base}.3mf"
    src_hash = _project_source_hash(task["projdir"], lib_hash, task["defines"])
    if not force and mf3.is_file() and task["cache"].get(f"build:{base}") == src_hash:
        return base, src_hash, False
    task["cache"].pop(f"build:{base}", None)  # a failed or interrupted export must not look current
    _export_openscad(task["scad"], task["defines"], mf3, "--enable=lazy-union")
    _recompress_zip(mf3)
    log(f"  built {base}.3mf (3D view only)")
    return base, src_hash, True


def _build_body(task, artifacts_dir, skip_render, force, lib_hash):
    """Copy pre-built STL/3MF from --artifacts, or build via headless OpenSCAD."""
    base = task["base"]
    scad = task["scad"]
    outdir = task["outdir"]
    defines = task["defines"]
    projdir = task["projdir"]

    outdir.mkdir(parents=True, exist_ok=True)
    stl = outdir / f"{base}.stl"
    mf3 = outdir / f"{base}.3mf"

    if artifacts_dir:
        copied = []
        for ext, dst in (("stl", stl), ("3mf", mf3)):
            src = artifacts_dir / f"{base}.{ext}"
            if src.is_file():
                shutil.copy2(src, dst)
                copied.append(ext)
        if "stl" in copied:
            os.chmod(stl, 0o644)
            if mf3.is_file():
                os.chmod(mf3, 0o644)
            log(f"  reused {base} ({', '.join(copied)}) from {artifacts_dir}")
            return base, None, True
        log(f"warning: {artifacts_dir / f'{base}.stl'} missing; falling back to build", err=True)

    if skip_render:
        return base, None, False

    src_hash = _project_source_hash(projdir, lib_hash, defines)
    cache_key = f"build:{base}"
    if not force and stl.is_file() and mf3.is_file() and task["cache"].get(cache_key) == src_hash:
        return base, src_hash, False

    task["cache"].pop(cache_key, None)
    _export_openscad(scad, defines, stl, "--export-format=binstl")
    _export_openscad(scad, defines, mf3, "--enable=lazy-union")
    log(f"  built {base}.stl + .3mf")
    return base, src_hash, True


def _emit_webp_and_thumb(src_png, out_webp, out_thumb, *, keep_png=False):
    resize_thumb = THUMB_RES.replace(",", "x")
    cmds = [
        ["magick", str(src_png), "-quality", "90", str(out_webp)],
        ["magick", str(src_png), "-filter", "Lanczos", "-resize", resize_thumb, "-quality", "85", str(out_thumb)],
    ]
    for cmd in cmds:
        proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout).strip()
            raise RuntimeError(f"magick failed for {cmd[-1]}:\n{detail}")
    if not keep_png and src_png.exists():
        src_png.unlink()


def render_f3d_view(stl, out_png, out_webp, out_thumb, view):
    opts = [
        str(stl),
        "--output", str(out_png),
        "--resolution", IMG_RES,
        "--up=+Z",
        "--ambient-occlusion",
        "--tone-mapping",
        "--anti-aliasing=ssaa",
        "--grid",
        "--grid-unit=10",
        "--grid-color=#343331",
        "--background-color=#1c1b1a",
        "--color=#d6d2c4",
        "--roughness=0.55",
        "--metallic=0.05",
        *F3D_VIEW_ARGS[view],
    ]
    egl_env = dict(os.environ)
    egl_vendor = egl_env.get("F3D_EGL_VENDOR")
    if egl_vendor:
        egl_env["__EGL_VENDOR_LIBRARY_FILENAMES"] = egl_vendor
    egl_env["LIBGL_ALWAYS_SOFTWARE"] = "1"
    egl_env["GALLIUM_DRIVER"] = "llvmpipe"

    proc = subprocess.run(
        ["f3d", "--rendering-backend=egl", *opts],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        env=egl_env,
    )
    if not (proc.returncode == 0 and out_png.is_file() and out_png.stat().st_size > 0):
        log(f"  f3d EGL failed for {out_png.name}, retrying under Xvfb+GLX", err=True)
        glx_env = dict(os.environ)
        glx_env["LIBGL_ALWAYS_SOFTWARE"] = "1"
        glx_env["__GLX_VENDOR_LIBRARY_NAME"] = "mesa"
        proc2 = subprocess.run(
            ["xvfb-run", "-a", "-s", "-screen 0 1024x1024x24", "f3d", "--rendering-backend=glx", *opts],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=glx_env,
        )
        if proc2.returncode != 0 or not out_png.is_file():
            detail = (proc2.stderr or proc2.stdout).strip()
            raise RuntimeError(f"f3d failed for {out_png.name}:\n{detail}")

    _emit_webp_and_thumb(out_png, out_webp, out_thumb, keep_png=(view == "iso"))


def render_assembly_view(scad_path, defines, out_png, out_webp, out_thumb, view):
    rot = VIEW_ROT[view]
    proj = "perspective" if view == "iso" else "ortho"
    ss = out_png.with_name(f"{out_png.stem}.ss.png")
    def_args = []
    for d in defines:
        def_args.extend(["-D", d])

    cmd = [
        "openscad",
        "--backend=Manifold",
        "--render",
        f"--camera=0,0,0,{rot},0",
        "--viewall",
        "--autocenter",
        f"--projection={proj}",
        "--colorscheme=Tomorrow Night",
        f"--imgsize={SS_IMG_RES}",
        *def_args,
        "-o", str(ss),
        str(scad_path),
    ]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=_openscad_env())
    if proc.returncode != 0 or not ss.is_file() or ss.stat().st_size == 0:
        if ss.exists():
            ss.unlink()
        detail = (proc.stderr or proc.stdout).strip()
        raise RuntimeError(f"OpenSCAD render failed for {out_png.name}:\n{detail}")

    resize_size = IMG_RES.replace(",", "x")
    mproc = subprocess.run(
        [
            "magick",
            str(ss),
            "-fill", "#1c1b1a",
            "-opaque", "#1d1f21",
            "-filter", "Lanczos",
            "-resize", resize_size,
            str(out_png),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    if ss.exists():
        ss.unlink()
    if mproc.returncode != 0 or not out_png.is_file():
        detail = (mproc.stderr or mproc.stdout).strip()
        raise RuntimeError(f"magick failed for {out_png.name}:\n{detail}")

    _emit_webp_and_thumb(out_png, out_webp, out_thumb, keep_png=(view == "iso"))


def _run_render_job(job):
    if job["kind"] == "f3d":
        render_f3d_view(job["stl"], job["out_png"], job["out_webp"], job["out_thumb"], job["view"])
    else:
        render_assembly_view(
            job["scad"], job["defines"], job["out_png"], job["out_webp"], job["out_thumb"], job["view"]
        )
    log(f"  rendered {job['out_webp'].name}")
    return job["project"], job["cache_key"], job["hash"]


def _collect_view_images(base, outdir):
    images = []
    for view in VIEWS:
        webp = outdir / f"{base}_{view}.webp"
        png = outdir / f"{base}_{view}.png"
        src = webp if webp.is_file() else (png if png.is_file() else None)
        if src is None:
            continue
        thumb = outdir / f"{base}_{view}_thumb.webp"
        entry = {"view": view, "src": f"img/{src.name}", "localFile": src.name}
        if thumb.is_file():
            entry["thumb"] = f"img/{thumb.name}"
            entry["thumbFile"] = thumb.name
        else:
            entry["thumb"] = entry["src"]
            entry["thumbFile"] = entry["localFile"]
        images.append(entry)
    return images


def _collect_artifact_ctx(base, label, outdir, repo, *, material=None, max_bed=None):
    stl = outdir / f"{base}.stl"
    if not stl.is_file():
        log(f"warning: {stl} missing — run `scad site` without --skip-render", err=True)
        return None
    mf3 = outdir / f"{base}.3mf"
    model_file = mf3 if mf3.is_file() else stl
    downloads = []
    for ext in ("stl", "3mf"):
        f = outdir / f"{base}.{ext}"
        if not f.is_file():
            continue
        url = f"https://github.com/{repo}/releases/download/latest/{f.name}" if repo else f"models/{f.name}"
        downloads.append({
            "label": ext.upper(),
            "url": url,
            "file": f.name,
            "localFile": f.name,
            "size": _fmt_bytes(f.stat().st_size),
        })
    stats = mesh_stats(stl, material=material)
    return {
        "label": label,
        "stl": f"models/{stl.name}",
        "stlFile": stl.name,
        "model": f"models/{model_file.name}",
        "modelFile": model_file.name,
        "maxBed": [float(v) for v in max_bed] if max_bed else None,
        "downloads": _split_downloads(downloads),
        "images": _collect_view_images(base, outdir),
        "stats": stats,
        "bodies": stats["bodies"] if stats else 1,
    }


def _collect_view_ctx(base, label, outdir):
    images = _collect_view_images(base, outdir)
    if not images:
        log(f"warning: no render for {base} — run `scad site` without --skip-render", err=True)
        return None
    mf3 = outdir / f"{base}.3mf"
    return {"label": label, "base": base, "images": images, "modelFile": mf3.name if mf3.is_file() else None}


def build_project_ctx(projdir, meta, repo):
    name = projdir.name
    outdir = projdir / "output"
    pr = meta.get("print", {})
    mat = pr.get("material")
    default_bed = pr.get("max_bed")

    secondary_parts = []
    assembly_views = []
    for part in meta["parts"]:
        base = f"{name}-{part['name']}"
        if part["render_only"]:
            v = _collect_view_ctx(base, part["name"], outdir)
            if v:
                assembly_views.append(v)
        else:
            art = _collect_artifact_ctx(
                base,
                part["name"],
                outdir,
                repo,
                material=mat,
                max_bed=part.get("max_bed") or default_bed,
            )
            if art:
                secondary_parts.append(art)

    primary = _collect_artifact_ctx(name, "Part", outdir, repo, material=mat, max_bed=default_bed)
    if primary is None:
        log(f"warning: {name} dropped — no printable STL", err=True)
        return None
    combined = primary["bodies"] > 1
    if combined:
        primary["label"] = "All parts"

    hero_src = _iso_or_first(assembly_views[0]["images"]) if assembly_views else None
    hero_base = assembly_views[0]["base"] if (hero_src and assembly_views) else name
    if hero_src is None:
        hero_src = _iso_or_first(primary["images"])
        hero_base = name
    if hero_src is None:
        log(f"warning: {name} dropped — no hero image", err=True)
        return None

    og_png = outdir / f"{hero_base}_iso.png"
    if og_png.is_file():
        og_image = f"img/{og_png.name}"
        og_image_file = og_png.name
    else:
        og_image = hero_src
        og_image_file = Path(hero_src).name

    stages = []
    for v in assembly_views:
        vlabel = "Assembled" if v["label"] == "assembly" else v["label"].replace("-", " ").capitalize()
        stages.append({
            "id": f"view-{v['label']}",
            "label": vlabel,
            "kind": "assembly",
            "images": v["images"],
            "stl": None,
            "model": f"models/{v['modelFile']}" if v["modelFile"] else None,
            "maxBed": None,
        })
    stages.append({
        "id": "plate",
        "label": primary["label"],
        "kind": "plate",
        "images": primary["images"],
        "stl": primary["stl"],
        "model": primary["model"],
        "maxBed": primary["maxBed"],
        "stats": primary["stats"],
        "downloads": primary["downloads"],
    })
    for part in secondary_parts:
        stages.append({
            "id": f"part-{part['label']}",
            "label": part["label"].replace("-", " ").capitalize(),
            "kind": "part",
            "images": part["images"],
            "stl": part["stl"],
            "model": part["model"],
            "maxBed": part["maxBed"],
            "stats": part["stats"],
            "downloads": part["downloads"],
        })

    scad_path = projdir / f"{name}.scad"
    scad_lines = len(scad_path.read_text(encoding="utf-8", errors="replace").splitlines())
    params = extract_params(scad_path)
    has_readme = (projdir / "README.md").is_file()

    toc = []
    if secondary_parts:
        toc.append({"id": "parts", "label": "Parts and files"})
    if meta["print"] or meta["bom"]:
        toc.append({"id": "print", "label": "Print and hardware"})
    if has_readme:
        toc.append({"id": "notes", "label": "Notes"})
    if params:
        toc.append({"id": "parameters", "label": "Parameters"})
    toc.append({"id": "source", "label": "Source code"})
    if meta["links"]:
        toc.append({"id": "links", "label": "Links"})

    pstats = primary["stats"]
    facts = {
        "dimensions": pstats["bbox"] if pstats else None,
        "volume": pstats["volume"] if pstats else None,
        "est_mass": pstats["estMass"] if pstats else None,
        "est_mass_material": pstats["estMassMaterial"] if pstats else None,
        "triangles": pstats["triangles"] if pstats else None,
        "material": mat,
        "supports": pr.get("supports"),
        "layer_height_mm": pr.get("layer_height_mm"),
        "walls": pr.get("walls"),
        "infill": pr.get("infill"),
        "watertight": "unknown" if pstats is None else ("yes" if pstats["watertight"] else "no"),
        "printed": meta["printed"],
    }

    spec_summary = []
    if combined:
        spec_summary.append(f"{primary['bodies']} parts")
    elif pstats:
        spec_summary.append(pstats["bbox"])
    if mat:
        spec_summary.append(mat.split(" (", 1)[0])
    if pr.get("supports") is False:
        spec_summary.append("no supports")
    elif pr.get("supports") is True:
        spec_summary.append("supports")

    search_text = " ".join([
        meta["title"],
        name,
        meta["description"],
        mat or "",
        " ".join(meta["tags"]),
    ]).lower()

    return {
        "name": name,
        "title": meta["title"],
        "description": meta["description"],
        "status": meta["status"],
        "printed": meta["printed"],
        "tags": meta["tags"],
        "print": meta["print"],
        "bom": meta["bom"],
        "links": meta["links"],
        "hero": {"src": hero_src, "alt": f"{meta['title']}, isometric view"},
        "ogImage": og_image,
        "ogImageFile": og_image_file,
        "facts": facts,
        "specSummary": spec_summary,
        "searchText": search_text,
        "primary": primary,
        "secondaryParts": secondary_parts,
        "assemblyViews": assembly_views,
        "stages": stages,
        "params": params,
        "toc": toc,
        "hasReadme": has_readme,
        "scadLines": scad_lines,
    }


def main(argv=None):
    default_jobs = max(1, min(os.cpu_count() or 4, 6))
    p = argparse.ArgumentParser(description="Build/render CADastrophe site assets and emit manifest JSON.")
    p.add_argument("--root", required=True, help="repo root (contains projects/)")
    p.add_argument("--manifest", required=True, help="output manifest JSON path")
    p.add_argument("--repo", help="GitHub owner/name for release download + source links")
    p.add_argument("--artifacts", help="directory of pre-built <base>.stl/.3mf (e.g. Nix result/)")
    p.add_argument("--skip-render", action="store_true", help="skip building/rendering; collect existing output/")
    p.add_argument("--placeholder-images", action="store_true", help="with --skip-render, write 1x1 placeholder PNGs for missing views")
    p.add_argument("--force", action="store_true", help="ignore render cache and rebuild everything")
    p.add_argument("--jobs", type=int, default=default_jobs, help=f"parallel workers (default: {default_jobs})")
    args = p.parse_args(argv)

    root = Path(args.root).resolve()
    manifest_path = Path(args.manifest).resolve()
    artifacts_dir = Path(args.artifacts).resolve() if args.artifacts else None
    jobs = max(1, args.jobs)

    if artifacts_dir and not artifacts_dir.is_dir():
        log(f"error: --artifacts directory does not exist: {artifacts_dir}", err=True)
        return 1

    # Ensure repo lib/ is on OPENSCADPATH for local runs outside the wrapper.
    lib_dir = root / "lib"
    if lib_dir.is_dir():
        cur = os.environ.get("OPENSCADPATH", "")
        parts = cur.split(os.pathsep) if cur else []
        if str(lib_dir) not in parts:
            os.environ["OPENSCADPATH"] = os.pathsep.join([str(lib_dir), *parts])

    lib_hash = _tree_hash(lib_dir.rglob("*.scad")) if lib_dir.is_dir() else ""

    project_entries = []
    for projdir in sorted(root.glob("projects/*/")):
        name = projdir.name
        if not NAME_RE.match(name) or not (projdir / f"{name}.scad").is_file():
            continue
        meta = project_meta.load(projdir)
        outdir = projdir / "output"
        cache = _load_cache(outdir)
        project_entries.append((projdir, meta, outdir, cache))

    # Stage A: build or reuse all printable STL/3MF bodies, and the assemblies' 3MFs, in parallel.
    build_tasks = []
    for projdir, meta, outdir, cache in project_entries:
        name = projdir.name
        scad = projdir / f"{name}.scad"
        build_tasks.append({
            "project": name,
            "base": name,
            "scad": scad,
            "projdir": projdir,
            "outdir": outdir,
            "defines": [],
            "render_only": False,
            "cache": cache,
        })
        for part in meta["parts"]:
            # The Nix artifacts never contain render_only parts, so --skip-render leaves nothing to do.
            if part["render_only"] and args.skip_render:
                continue
            build_tasks.append({
                "project": name,
                "base": f"{name}-{part['name']}",
                "scad": scad,
                "projdir": projdir,
                "outdir": outdir,
                "defines": list(part["defines"]),
                "render_only": part["render_only"],
                "cache": cache,
            })

    caches_by_name = {p.name: (outdir, cache) for p, _m, outdir, cache in project_entries}
    try:
        if not args.skip_render or artifacts_dir:
            with concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as ex:
                futs = {
                    (
                        ex.submit(_build_assembly, t, args.force, lib_hash)
                        if t["render_only"]
                        else ex.submit(_build_body, t, artifacts_dir, args.skip_render, args.force, lib_hash)
                    ): t
                    for t in build_tasks
                }
                for fut in concurrent.futures.as_completed(futs):
                    task = futs[fut]
                    base, src_hash, _did_build = fut.result()
                    if src_hash is not None:
                        caches_by_name[task["project"]][1][f"build:{base}"] = src_hash

        # Stage B: render all stale/missing f3d and OpenSCAD assembly PNGs in parallel.
        if not args.skip_render:
            render_jobs = []
            skipped_views = 0
            for projdir, meta, outdir, cache in project_entries:
                name = projdir.name
                scad = projdir / f"{name}.scad"
                outdir.mkdir(parents=True, exist_ok=True)

                body_bases = [name] + [
                    f"{name}-{part['name']}" for part in meta["parts"] if not part["render_only"]
                ]
                for base in body_bases:
                    stl = outdir / f"{base}.stl"
                    if not stl.is_file():
                        continue
                    stl_sig = _sha256_bytes(f"{RENDER_VERSION}:{IMG_RES}:{THUMB_RES}:{_file_hash(stl)}".encode("utf-8"))
                    for view in VIEWS:
                        out_png = outdir / f"{base}_{view}.png"
                        out_webp = outdir / f"{base}_{view}.webp"
                        out_thumb = outdir / f"{base}_{view}_thumb.webp"
                        ck = f"render:{base}_{view}"
                        iso_ok = view != "iso" or out_png.is_file()
                        if not args.force and out_webp.is_file() and out_thumb.is_file() and iso_ok and cache.get(ck) == stl_sig:
                            skipped_views += 1
                            continue
                        cache.pop(ck, None)
                        render_jobs.append({
                            "kind": "f3d",
                            "project": name,
                            "stl": stl,
                            "out_png": out_png,
                            "out_webp": out_webp,
                            "out_thumb": out_thumb,
                            "view": view,
                            "cache_key": ck,
                            "hash": stl_sig,
                        })

                for part in meta["parts"]:
                    if not part["render_only"]:
                        continue
                    base = f"{name}-{part['name']}"
                    defs = list(part["defines"])
                    asm_sig = _sha256_bytes(
                        f"{RENDER_VERSION}:{IMG_RES}:{THUMB_RES}:{SS_IMG_RES}:{_project_source_hash(projdir, lib_hash, defs)}".encode("utf-8")
                    )
                    for view in VIEWS:
                        out_png = outdir / f"{base}_{view}.png"
                        out_webp = outdir / f"{base}_{view}.webp"
                        out_thumb = outdir / f"{base}_{view}_thumb.webp"
                        ck = f"render:{base}_{view}"
                        iso_ok = view != "iso" or out_png.is_file()
                        if not args.force and out_webp.is_file() and out_thumb.is_file() and iso_ok and cache.get(ck) == asm_sig:
                            skipped_views += 1
                            continue
                        cache.pop(ck, None)
                        render_jobs.append({
                            "kind": "asm",
                            "project": name,
                            "scad": scad,
                            "defines": defs,
                            "out_png": out_png,
                            "out_webp": out_webp,
                            "out_thumb": out_thumb,
                            "view": view,
                            "cache_key": ck,
                            "hash": asm_sig,
                        })

            if render_jobs:
                log(f"rendering {len(render_jobs)} view(s) with {jobs} worker(s) ({skipped_views} cached)")
                with concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as ex:
                    futs = [ex.submit(_run_render_job, j) for j in render_jobs]
                    for fut in concurrent.futures.as_completed(futs):
                        proj_name, ck, sig = fut.result()
                        caches_by_name[proj_name][1][ck] = sig
            elif skipped_views:
                log(f"all {skipped_views} view(s) up to date (cached)")
    finally:
        if not args.skip_render:
            for cache_dir, cache in caches_by_name.values():
                if cache_dir.is_dir():
                    _save_cache(cache_dir, cache)

    if args.placeholder_images:
        _ensure_placeholder_images(project_entries)

    # Stage C: assemble manifest JSON.
    projects = []
    dropped = []
    for projdir, meta, _outdir, _cache in project_entries:
        ctx = build_project_ctx(projdir, meta, args.repo)
        if ctx is None:
            dropped.append(projdir.name)
            continue
        projects.append(ctx)

    if dropped:
        log(f"warning: {len(dropped)} project(s) dropped (no STL or no render): {', '.join(dropped)}", err=True)

    projects.sort(key=lambda pr: (pr["status"] != "released", pr["name"]))

    manifest = {
        "siteTitle": SITE_TITLE,
        "repo": args.repo or None,
        "builtFrom": git_built_from(root),
        "projects": projects,
    }
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    log(f"manifest: {len(projects)} project(s) -> {manifest_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
