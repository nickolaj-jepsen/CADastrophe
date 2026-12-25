#!/usr/bin/env python3
"""Unified Python CLI for CADastrophe OpenSCAD projects.

Replaces the legacy bash+heredoc `scripts/scad.sh` with a single Python tool
sharing `geometry_report`, `mesh_diag`, `project_meta`, `scad_check`,
`bosl2_docs`, and `site_assets`.
"""
import argparse
import concurrent.futures
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

import bosl2_docs  # noqa: E402
import geometry_report  # noqa: E402
import mesh_diag  # noqa: E402
import project_meta  # noqa: E402
import scad_check  # noqa: E402

NAME_RE = re.compile(r"^[a-z0-9-]+$")
COLORSCHEME = os.environ.get("SCAD_COLORSCHEME", "Tomorrow")
DEFAULT_IMGSIZE = os.environ.get("SCAD_IMGSIZE", "900,900")
FONT = "DejaVu-Sans"

VIEW_ROT = {
    "iso": "55,0,25",
    "front": "90,0,0",
    "back": "90,0,180",
    "right": "90,0,90",
    "left": "90,0,270",
    "top": "0,0,0",
    "bottom": "180,0,0",
}

HELP_TEXT = """\
scad — OpenSCAD project tool for CADastrophe

Usage:
  scad new <name>                 scaffold projects/<name>/ (lib/cadastrophe + project.toml)
  scad inspect <name> [opts]      single-build geometry + echoes/warnings + renders (--json)
      --view V | --all | --all6 | --views v1,v2,...
      --heatmap | --bed-map | --no-render | --no-fallback
      --expect-bodies N | --expect-euler E | --expect-z0 | --expect-stable | --max-bed WxDxH
      --overhang-deg D | --max-overhang-area MM2 | --max-unsupported-ceiling MM2 | --min-wall MM
      --material MAT | --density G_CM3 | --from-scad | --color
      -D name=value | --tag t | --no-strict | --allow-warnings
  scad render <name> [opts]       render PNG/SVG view(s) -> output/
      --view iso|front|top|right|left|back|bottom   (default: iso)
      --views v1,v2,...           custom montage grid
      --all | --all6              2x2 or 3x2 parallel montage
      --section x|y|z[=offset]    3D cross-section cut (default: bbox center)
      --section-2d x|y|z[=offset] 2D SVG->gridded PNG projection cut (zero GL)
      --cutaway                   remove +x+y+z octant
      --heatmap [--overhang-deg D] zero-GL overhang/bridge heatmap PNG
      --bed-map                   zero-GL gridded XY bed-contact PNG
      --size WxH | --camera SPEC | --focus x,y,z,dist | --from-scad | --color
      -D name=value | --tag t | --allow-warnings
  scad verify <name> [opts]       build STL and run strict geometry/printability checks
      --json | --expect-empty | --all-parts | --no-strict | --allow-warnings
      --expect-bodies N | --expect-euler E | --expect-z0 | --expect-stable | --max-bed WxDxH
      --overhang-deg D | --max-overhang-area MM2 | --max-unsupported-ceiling MM2 | --min-wall MM
      --material MAT | --density G_CM3 | -D name=value | --tag t
  scad check [<name>|--all] [--jobs N] [--allow-warnings] [--json]
                                  validate project.toml + parts + checks + sweeps (parallel)
  scad sweep <name> --sweep var=v1,v2,... [verify opts] [--jobs N]
                                  verify parameter extremes across a design range (parallel)
  scad diff <name> [ref] [--view V] [--heatmap] [--json] [-D ...]
                                  numeric + boolean vol + visual BEFORE|AFTER|DIFF against git ref
  scad build <name|--all> [-D ...] [--tag t] [--jobs N]
                                  export STL + lazy-union 3MF (plus [[parts]] <name>-<part>.*)
  scad docs <query> [opts]        offline BOSL2 + cadastrophe lookup (--list, --examples, --json)
  scad validate [<name>|--all]    validate optional projects/<name>/project.toml
  scad index [--write|--check]    sync or verify project list in README.md
  scad site [--serve] [--skip-render] [--placeholder-images] [--force] [--artifacts DIR] [--jobs N]
                                  build assets in parallel + build Astro gallery -> _site/
  scad slice <name> [-D ...] [--tag t] [--json]
                                  optional prusa-slicer/orca-slicer dry run using project.toml [print]
  scad clean [<name>|--all]       remove generated files inside projects/<name>/output/
  scad list                       list projects
  scad help                       this help
"""


def die(msg, code=1):
    print(f"scad: {msg}", file=sys.stderr)
    sys.exit(code)


def validate_name(name, label="project name"):
    if not name or name.startswith("-") or not NAME_RE.match(name):
        die(f"invalid {label} '{name}' (lowercase letters, digits, hyphens only)")


def find_root():
    cur = Path.cwd().resolve()
    for d in (cur, *cur.parents):
        if (d / "flake.nix").exists() and (d / "projects").is_dir():
            return d
    return cur


def _ensure_local_lib(root):
    lib_dir = root / "lib"
    if lib_dir.is_dir():
        cur = os.environ.get("OPENSCADPATH", "")
        parts = cur.split(os.pathsep) if cur else []
        if str(lib_dir) not in parts:
            os.environ["OPENSCADPATH"] = os.pathsep.join([str(lib_dir), *parts])


def project_scad(root, name):
    validate_name(name)
    f = root / "projects" / name / f"{name}.scad"
    if not f.is_file():
        die(f"no such project '{name}' (expected {f})")
    return f


def project_outdir(root, name):
    validate_name(name)
    d = root / "projects" / name / "output"
    d.mkdir(parents=True, exist_ok=True)
    return d


def discover_projects(root):
    pdir = root / "projects"
    if not pdir.is_dir():
        return []
    out = []
    for p in sorted(pdir.iterdir()):
        if p.is_dir() and NAME_RE.match(p.name) and (p / f"{p.name}.scad").is_file():
            out.append(p.name)
    return out


def _headless_env(extra_openscadpath=None):
    env = dict(os.environ)
    env.pop("DISPLAY", None)
    env.pop("WAYLAND_DISPLAY", None)
    env["QT_QPA_PLATFORM"] = "offscreen"
    if extra_openscadpath:
        cur = env.get("OPENSCADPATH", "")
        parts = [str(extra_openscadpath)] + ([cur] if cur else [])
        env["OPENSCADPATH"] = os.pathsep.join(parts)
    return env


def _scad_common_flags(allow_warnings=False):
    flags = ["--backend=Manifold", "--enable=predictible-output"]
    if not allow_warnings:
        flags.append("--hardwarnings")
    return flags


def _normalize_imgsize(spec):
    cleaned = spec.replace("x", ",").replace("X", ",")
    if not re.match(r"^\d+,\d+$", cleaned):
        die(f"--size must be WxH, e.g. 900x900 (got '{spec}')")
    return cleaned


def compute_tile(count):
    if count <= 2:
        return f"{max(1, count)}x1"
    if count <= 4:
        return "2x2"
    cols = math.ceil(math.sqrt(count))
    rows = math.ceil(count / cols)
    return f"{cols}x{rows}"


def _parse_section_spec(spec):
    if "=" in spec:
        axis, offset = spec.split("=", 1)
        if not re.match(r"^-?\d+(\.\d+)?$", offset):
            die(f"invalid section offset '{offset}' in '{spec}'")
    else:
        axis, offset = spec, None
    if axis not in ("x", "y", "z"):
        die(f"section axis must be x, y, or z (optional =offset), got '{spec}'")
    return axis, offset


def _load_project_meta_safe(root, name):
    pdir = root / "projects" / name
    try:
        return project_meta.load(pdir)
    except Exception:
        return {"print": {}, "parts": [], "checks": [], "sweeps": []}


def _defines_match_render_only(meta, defines):
    if not defines:
        return False
    norm = {d.strip().replace(" ", "") for d in defines}
    for part in meta.get("parts", []):
        if not part.get("render_only"):
            continue
        pdefs = {d.strip().replace(" ", "") for d in part.get("defines", [])}
        if pdefs and pdefs.issubset(norm):
            return True
    return False


def _build_stl(scad, out, *, defines=(), allow_warnings=False, summary_file=None, extra_openscadpath=None):
    cmd = ["openscad", *_scad_common_flags(allow_warnings), "--export-format=binstl"]
    for d in defines:
        cmd.extend(["-D", d])
    if summary_file is not None:
        cmd.extend(["--summary=all", f"--summary-file={summary_file}"])
    cmd.extend(["-o", str(out), str(scad)])
    return subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=_headless_env(extra_openscadpath=extra_openscadpath),
    )


def _build_3mf(scad, out, *, defines=(), allow_warnings=False):
    cmd = ["openscad", *_scad_common_flags(allow_warnings), "--enable=lazy-union"]
    for d in defines:
        cmd.extend(["-D", d])
    cmd.extend(["-o", str(out), str(scad)])
    return subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=_headless_env(),
    )


def _render_png(
    scad,
    out,
    rot,
    *,
    defines=(),
    is_wrapper=False,
    imgsize=DEFAULT_IMGSIZE,
    camera=None,
    focus=None,
):
    if camera:
        cam_args = [f"--camera={camera}"]
    elif focus:
        parts = [p.strip() for p in focus.split(",")]
        if len(parts) != 4:
            die("--focus needs x,y,z,dist")
        fx, fy, fz, fdist = parts
        cam_args = [f"--camera={fx},{fy},{fz},{rot},{fdist}"]
    else:
        cam_args = [f"--camera=0,0,0,{rot},0", "--viewall", "--autocenter"]

    cmd = [
        "openscad",
        "--backend=Manifold",
        "--render",
        *cam_args,
        "--projection=ortho",
        "--view=axes,scales",
        f"--colorscheme={COLORSCHEME}",
        f"--imgsize={imgsize}",
    ]
    if not is_wrapper:
        for d in defines:
            cmd.extend(["-D", d])
    cmd.extend(["-o", str(out), str(scad)])
    return subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=_headless_env())


def _overlay_text(png, text):
    subprocess.run(
        [
            "magick",
            str(png),
            "-font", FONT,
            "-pointsize", "20",
            "-fill", "white",
            "-undercolor", "#000000aa",
            "-gravity", "SouthWest",
            "-annotate", "+10+10", text,
            str(png),
        ],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )


def _bbox_line_from_report(report):
    b = report["bbox_mm"]
    return f"X:{b['x']:.1f}  Y:{b['y']:.1f}  Z:{b['z']:.1f}"


def _prepare_render_src(scad, stl, tmp_dir, *, force_scad=False, meta=None, defines=()):
    """Reuse built STL via import() unless --from-scad/--color or render_only part."""
    if (
        not force_scad
        and stl is not None
        and Path(stl).is_file()
        and not _defines_match_render_only(meta or {}, defines)
    ):
        wrap = Path(tmp_dir) / "import.scad"
        stl_posix = Path(stl).resolve().as_posix()
        wrap.write_text(f'import("{stl_posix}");\n', encoding="utf-8")
        return wrap, True
    return Path(scad), False


def _render_montage(
    base, outdir, scad, stl, bbox_str, views_csv, out_name, tile, tmp_dir,
    *, defines=(), force_scad=False, meta=None, imgsize=DEFAULT_IMGSIZE, camera=None, focus=None,
):
    views = [v.strip() for v in views_csv.split(",") if v.strip()]
    if not views:
        die("render: --views list is empty")
    for v in views:
        if v not in VIEW_ROT:
            die(f"render: unknown view '{v}' (iso|front|top|right|left|back|bottom)")

    rsrc, is_wrap = _prepare_render_src(scad, stl, tmp_dir, force_scad=force_scad, meta=meta, defines=defines)
    sub = Path(tmp_dir) / f"montage_{out_name}"
    sub.mkdir(parents=True, exist_ok=True)

    def _one(v):
        png = sub / f"{v}.png"
        proc = _render_png(
            rsrc, png, VIEW_ROT[v],
            defines=defines, is_wrapper=is_wrap, imgsize=imgsize, camera=camera, focus=focus,
        )
        return v, proc

    errors = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(len(views), 6)) as ex:
        for v, proc in ex.map(_one, views):
            if proc.returncode != 0:
                errors.append(f"{v}: {(proc.stderr or proc.stdout).strip()}")
    if errors:
        raise RuntimeError("one or more views failed:\n" + "\n".join(errors))

    grid = Path(outdir) / f"{base}_{out_name}.png"
    mcmd = [
        "montage",
        "-font", FONT,
        "-pointsize", "16",
        "-background", "white",
        "-tile", tile,
        "-geometry", "+6+6",
        "-border", "1",
        "-bordercolor", "#888888",
    ]
    for v in views:
        mcmd.extend(["-label", v.upper(), str(sub / f"{v}.png")])
    mcmd.append(str(grid))
    subprocess.run(mcmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    _overlay_text(grid, f"bbox  {bbox_str} mm")
    return grid


def _resolve_material_and_density(meta, material_arg, density_arg):
    eff_material = material_arg if material_arg is not None else meta.get("print", {}).get("material")
    if density_arg is not None:
        return float(density_arg), (
            f"{density_arg:.2f} g/cm^3" if not eff_material else geometry_report.material_density(eff_material)[1]
        )
    if eff_material:
        return geometry_report.material_density(eff_material)
    return 1.27, "PETG"


def _run_report_on_stl(
    stl,
    *,
    meta=None,
    strict=True,
    expect_bodies=None,
    expect_euler=None,
    expect_z0=False,
    expect_stable=False,
    max_bed=None,
    overhang_deg=45.0,
    max_overhang_area=None,
    max_unsupported_ceiling=None,
    min_wall=None,
    material=None,
    density=None,
):
    meta = meta or {}
    bed_mm = None
    if max_bed is not None:
        bed_mm = geometry_report.parse_bed_mm(max_bed)
    elif meta.get("print", {}).get("max_bed"):
        bed_mm = [float(v) for v in meta["print"]["max_bed"]]

    dens, mat_label = _resolve_material_and_density(meta, material, density)
    mesh = geometry_report.load_single_mesh(str(stl))
    report = geometry_report.build_report(
        mesh,
        overhang_deg=overhang_deg,
        bed_mm=bed_mm,
        material_density_val=dens,
        material_label=mat_label,
        check_thin_walls=min_wall is not None,
        thin_wall_threshold_mm=min_wall if min_wall is not None else 0.8,
    )
    failures = geometry_report.evaluate_checks(
        report,
        strict=strict,
        expect_bodies=expect_bodies,
        expect_euler=expect_euler,
        expect_z0=expect_z0,
        expect_stable=expect_stable,
        max_overhang_area=max_overhang_area,
        max_unsupported_ceiling=max_unsupported_ceiling,
        min_wall_mm=min_wall,
    )
    return report, failures


def slicer_flags_from_print(print_cfg):
    """Map project.toml [print] settings to prusa-slicer CLI flags."""
    if not isinstance(print_cfg, dict):
        return []
    flags = []
    lh = print_cfg.get("layer_height_mm")
    if isinstance(lh, (int, float)) and not isinstance(lh, bool) and lh > 0:
        flags.extend(["--layer-height", str(lh)])
    walls = print_cfg.get("walls")
    if isinstance(walls, int) and not isinstance(walls, bool) and walls > 0:
        flags.extend(["--perimeters", str(walls)])
    infill = print_cfg.get("infill")
    if isinstance(infill, (int, float)) and not isinstance(infill, bool):
        pct = infill * 100.0 if 0 < infill <= 1 else float(infill)
        flags.extend(["--fill-density", f"{pct:g}%"])
    elif isinstance(infill, str):
        m = re.search(r"(\d+(?:\.\d+)?)", infill)
        if m:
            flags.extend(["--fill-density", f"{m.group(1)}%"])
    if print_cfg.get("supports") is True:
        flags.append("--support-material")
    return flags


def _add_common_verify_args(p):
    p.add_argument("-D", "--define", dest="defines", action="append", default=[], metavar="NAME=VAL")
    p.add_argument("--tag", default="")
    p.add_argument("--allow-warnings", action="store_true")
    p.add_argument("--expect-bodies", type=int, default=None)
    p.add_argument("--expect-euler", type=int, default=None)
    p.add_argument("--expect-z0", action="store_true")
    p.add_argument("--expect-stable", action="store_true")
    p.add_argument("--max-bed", default=None)
    p.add_argument("--overhang-deg", type=float, default=45.0)
    p.add_argument("--max-overhang-area", type=float, default=None)
    p.add_argument("--max-unsupported-ceiling", type=float, default=None)
    p.add_argument("--min-wall", type=float, default=None)
    p.add_argument("--material", default=None)
    p.add_argument("--density", type=float, default=None)


# ---------------------------------------------------------------------------
# Subcommands
# ---------------------------------------------------------------------------

def cmd_new(root, argv):
    p = argparse.ArgumentParser(prog="scad new")
    p.add_argument("name")
    args = p.parse_args(argv)
    name = args.name
    validate_name(name)
    d = root / "projects" / name
    if d.exists():
        die(f"project '{name}' already exists at {d}")
    modname = name.replace("-", "_")
    (d / "output").mkdir(parents=True, exist_ok=True)
    (d / f"{name}.scad").write_text(
        f"""include <BOSL2/std.scad>
include <cadastrophe/fdm.scad>
include <cadastrophe/hardware.scad>
$fa = 2; $fs = 0.5;   // curve resolution: Manifold makes fine curves cheap

// --- parameters (mm) ---
size   = 30;
wall   = 2;
fillet = 3;

assert_fits_bed([size, size, size]);

module {modname}() {{
    // A hollow rounded box sitting on z=0 — replace with your part.
    diff()
        cuboid([size, size, size], rounding = fillet, edges = "Z", anchor = BOTTOM) {{
            position(TOP) up(CADA_EPS) tag("remove")
                cuboid([size - 2 * wall, size - 2 * wall, size - wall], anchor = TOP);
            tag("remove") foot_relief() rect([size, size], rounding = fillet);
        }}
}}

{modname}();
""",
        encoding="utf-8",
    )
    (d / "README.md").write_text(
        f"""# {name}

One-line description of the part and what it is for.

**Key params:** size=30, wall=2, fillet=3 (mm)

**Print:** orientation / 0.2 mm layers / supports?
""",
        encoding="utf-8",
    )
    (d / "project.toml").write_text(
        f"""# Metadata for the gallery site and release pipeline. All keys are
# optional — delete what does not apply. `scad validate {name}` checks it.

[project]
title = "{name}"
description = ""
status = "wip"              # wip | released
printed = false             # set true ONLY after a real test print
tags = []

[print]
layer_height_mm = 0.2
supports = false
max_bed = [256, 256, 256]

[[checks]]
name = "default"
expect_bodies = 1
expect_z0 = true

# Multi-part projects: one [[parts]] block per body. Each adds
# <name>-<part>.stl/.3mf artifacts next to the full <name>.stl.
# [[parts]]
# name = "bracket"
# defines = ['part="bracket"']
# expect_bodies = 1
# expect_z0 = true

# render_only = true marks a view, not a printable body: the gallery shows
# it as pictures and in 3D with its color()s. Never a download, never measured.
# [[parts]]
# name = "assembly"
# defines = ['part="assembly"']
# render_only = true

# [[bom]]
# name = "M4x10 socket head"
# qty = 4
# spec = ""
# link = ""

# [[links]]
# label = ""
# url = ""
""",
        encoding="utf-8",
    )
    print(f"Created projects/{name}/")
    print(f"Next: edit projects/{name}/{name}.scad and project.toml, then run: scad inspect {name} --heatmap --bed-map")
    return 0


def cmd_render(root, argv):
    p = argparse.ArgumentParser(prog="scad render")
    p.add_argument("name")
    p.add_argument("--view", default="iso")
    p.add_argument("--views", default="")
    p.add_argument("--all", dest="do_all", action="store_true")
    p.add_argument("--all6", dest="do_all6", action="store_true")
    p.add_argument("--cutaway", action="store_true")
    p.add_argument("--heatmap", action="store_true")
    p.add_argument("--bed-map", dest="bed_map", action="store_true")
    p.add_argument("--section", default="")
    p.add_argument("--section-2d", dest="section2d", default="")
    p.add_argument("--overhang-deg", type=float, default=45.0)
    p.add_argument("--size", default=DEFAULT_IMGSIZE)
    p.add_argument("--camera", default=None)
    p.add_argument("--focus", default=None)
    p.add_argument("--from-scad", "--color", dest="force_scad", action="store_true")
    p.add_argument("--allow-warnings", action="store_true")
    p.add_argument("-D", "--define", dest="defines", action="append", default=[])
    p.add_argument("--tag", default="")
    args = p.parse_args(argv)

    if args.tag:
        validate_name(args.tag, "--tag")
    if args.cutaway and (args.section or args.section2d):
        die("render: --cutaway cannot be combined with --section or --section-2d")
    if args.section and args.section2d:
        die("render: --section cannot be combined with --section-2d")

    imgsize = _normalize_imgsize(args.size)
    if args.section:
        _parse_section_spec(args.section)
    if args.section2d:
        _parse_section_spec(args.section2d)
    if not (args.cutaway or args.section or args.section2d or args.heatmap or args.bed_map
            or args.do_all or args.do_all6 or args.views):
        if args.view not in VIEW_ROT:
            die(f"render: unknown view '{args.view}' (iso|front|top|right|left|back|bottom)")

    scad = project_scad(root, args.name)
    outdir = project_outdir(root, args.name)
    meta = _load_project_meta_safe(root, args.name)
    base = f"{args.name}_{args.tag}" if args.tag else args.name
    stl = outdir / f"{base}.stl"

    proc = _build_stl(scad, stl, defines=args.defines, allow_warnings=args.allow_warnings)
    if proc.returncode != 0 or not stl.is_file():
        print(proc.stderr or proc.stdout, file=sys.stderr)
        return 1

    mesh = geometry_report.load_single_mesh(str(stl))
    report = geometry_report.build_report(mesh, overhang_deg=args.overhang_deg)
    bbox_str = _bbox_line_from_report(report)
    w, h = (int(x) for x in imgsize.split(","))

    emitted = False
    if args.heatmap:
        hm = outdir / f"{base}_heatmap.png"
        mesh_diag.render_heatmap(mesh, str(hm), width=700, height=700, overhang_deg=args.overhang_deg)
        print(hm)
        emitted = True
    if args.bed_map:
        bm = outdir / f"{base}_bedmap.png"
        mesh_diag.render_bed_map(mesh, str(bm), width=700, height=700)
        print(bm)
        emitted = True

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        if args.section2d:
            axis, offset = _parse_section_spec(args.section2d)
            c = report["bbox_center"]
            cut_pos = offset if offset is not None else f"{c[axis]:.4f}"
            sec_scad = tmp_dir / "sec2d.scad"
            stl_posix = stl.resolve().as_posix()
            if axis == "z":
                sec_scad.write_text(
                    f'projection(cut = true) translate([0, 0, -({cut_pos})]) import("{stl_posix}");\n',
                    encoding="utf-8",
                )
            elif axis == "x":
                sec_scad.write_text(
                    f'projection(cut = true) rotate([0, -90, 0]) translate([-({cut_pos}), 0, 0]) import("{stl_posix}");\n',
                    encoding="utf-8",
                )
            else:
                sec_scad.write_text(
                    f'projection(cut = true) rotate([90, 0, 0]) translate([0, -({cut_pos}), 0]) import("{stl_posix}");\n',
                    encoding="utf-8",
                )
            svg = outdir / f"{base}_section2d_{axis}.svg"
            png = outdir / f"{base}_section2d_{axis}.png"
            sproc = subprocess.run(
                ["openscad", "--backend=Manifold", "-o", str(svg), str(sec_scad)],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=_headless_env(),
            )
            if sproc.returncode != 0 or not svg.is_file():
                print(sproc.stderr or sproc.stdout, file=sys.stderr)
                return 1
            mesh_diag.render_section_2d_png(
                str(svg), str(png), width=w, height=h,
                footer_text=f"section2d {axis}={cut_pos} mm  |  bbox  {bbox_str} mm",
            )
            print(png)
            emitted = True

        if args.cutaway or args.section:
            c = report["bbox_center"]
            cx, cy, cz = c["x"], c["y"], c["z"]
            b = report["bbox_mm"]
            big = 4.0 * max(b["x"], b["y"], b["z"]) + 100.0
            cut_scad = tmp_dir / "cut.scad"
            stl_posix = stl.resolve().as_posix()
            if args.cutaway:
                out_png = outdir / f"{base}_cutaway.png"
                cut_scad.write_text(
                    f"big = {big:.2f}; cx = {cx:.4f}; cy = {cy:.4f}; cz = {cz:.4f};\n"
                    f'difference() {{\n  import("{stl_posix}");\n'
                    f"  translate([cx, cy, cz]) cube(big);\n}}\n",
                    encoding="utf-8",
                )
            else:
                axis, offset = _parse_section_spec(args.section)
                if offset is not None:
                    if axis == "x":
                        cx = float(offset)
                    elif axis == "y":
                        cy = float(offset)
                    else:
                        cz = float(offset)
                out_png = outdir / f"{base}_section_{axis}.png"
                off_expr = {
                    "x": "[cx - big, cy - big/2, cz - big/2]",
                    "y": "[cx - big/2, cy - big, cz - big/2]",
                    "z": "[cx - big/2, cy - big/2, cz - big]",
                }[axis]
                cut_scad.write_text(
                    f"big = {big:.2f}; cx = {cx:.4f}; cy = {cy:.4f}; cz = {cz:.4f};\n"
                    f'intersection() {{\n  import("{stl_posix}");\n'
                    f"  translate({off_expr}) cube(big);\n}}\n",
                    encoding="utf-8",
                )
            rproc = _render_png(
                cut_scad, out_png, VIEW_ROT["iso"],
                is_wrapper=True, imgsize=imgsize, camera=args.camera, focus=args.focus,
            )
            if rproc.returncode != 0:
                print(rproc.stderr or rproc.stdout, file=sys.stderr)
                return 1
            _overlay_text(out_png, f"bbox  {bbox_str} mm")
            print(out_png)
            emitted = True

        if emitted and not (args.do_all or args.do_all6 or args.views):
            return 0

        if args.do_all6:
            print(_render_montage(
                base, outdir, scad, stl, bbox_str, "iso,front,back,right,left,bottom", "views6", "3x2",
                tmp_dir, defines=args.defines, force_scad=args.force_scad, meta=meta,
                imgsize=imgsize, camera=args.camera, focus=args.focus,
            ))
            return 0
        if args.do_all:
            print(_render_montage(
                base, outdir, scad, stl, bbox_str, "iso,front,top,right", "views", "2x2",
                tmp_dir, defines=args.defines, force_scad=args.force_scad, meta=meta,
                imgsize=imgsize, camera=args.camera, focus=args.focus,
            ))
            return 0
        if args.views:
            views = [v.strip() for v in args.views.split(",") if v.strip()]
            print(_render_montage(
                base, outdir, scad, stl, bbox_str, args.views, "views", compute_tile(len(views)),
                tmp_dir, defines=args.defines, force_scad=args.force_scad, meta=meta,
                imgsize=imgsize, camera=args.camera, focus=args.focus,
            ))
            return 0

        rsrc, is_wrap = _prepare_render_src(
            scad, stl, tmp_dir, force_scad=args.force_scad, meta=meta, defines=args.defines
        )
        out_png = outdir / f"{base}_{args.view}.png"
        rproc = _render_png(
            rsrc, out_png, VIEW_ROT[args.view],
            defines=args.defines, is_wrapper=is_wrap, imgsize=imgsize, camera=args.camera, focus=args.focus,
        )
        if rproc.returncode != 0:
            print(rproc.stderr or rproc.stdout, file=sys.stderr)
            return 1
        _overlay_text(out_png, f"bbox  {bbox_str} mm")
        print(out_png)
    return 0


def cmd_inspect(root, argv):
    p = argparse.ArgumentParser(prog="scad inspect")
    p.add_argument("name")
    p.add_argument("--json", dest="emit_json", action="store_true")
    p.add_argument("--no-render", action="store_true")
    p.add_argument("--no-fallback", action="store_true")
    p.add_argument("--fallback-diag", action="store_true")
    p.add_argument("--all", dest="do_all", action="store_true")
    p.add_argument("--all6", dest="do_all6", action="store_true")
    p.add_argument("--heatmap", action="store_true")
    p.add_argument("--bed-map", dest="bed_map", action="store_true")
    p.add_argument("--no-strict", action="store_true")
    p.add_argument("--strict", action="store_true")
    p.add_argument("--from-scad", "--color", dest="force_scad", action="store_true")
    p.add_argument("--view", default="iso")
    p.add_argument("--views", default="")
    p.add_argument("--size", default=DEFAULT_IMGSIZE)
    _add_common_verify_args(p)
    args = p.parse_args(argv)

    if args.tag:
        validate_name(args.tag, "--tag")
    imgsize = _normalize_imgsize(args.size)
    strict = not args.no_strict
    fallback_diag = not args.no_fallback

    scad = project_scad(root, args.name)
    outdir = project_outdir(root, args.name)
    meta = _load_project_meta_safe(root, args.name)
    base = f"{args.name}_{args.tag}" if args.tag else args.name
    stl = outdir / f"{base}.stl"

    outputs = []
    warnings = []
    echoes = []
    failures = []
    geometry = None
    render_time_ms = None
    build_rc = 0
    geom_rc = 0

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        summary_file = tmp_dir / "summary.json"
        bproc = _build_stl(
            scad, stl, defines=args.defines, allow_warnings=args.allow_warnings, summary_file=summary_file
        )
        build_rc = bproc.returncode
        if summary_file.is_file():
            try:
                render_time_ms = json.loads(summary_file.read_text(encoding="utf-8")).get("time", {}).get("total")
            except Exception:
                pass
        for raw in (bproc.stderr or "").splitlines():
            line = raw.strip()
            if line.startswith("ECHO:"):
                echoes.append(line[5:].strip())
            elif line.startswith("WARNING:"):
                warnings.append(line)
            elif line.startswith("ERROR:"):
                failures.append(line)

        if build_rc == 0 and stl.is_file() and stl.stat().st_size > 0:
            try:
                report, g_failures = _run_report_on_stl(
                    stl,
                    meta=meta,
                    strict=strict,
                    expect_bodies=args.expect_bodies,
                    expect_euler=args.expect_euler,
                    expect_z0=args.expect_z0,
                    expect_stable=args.expect_stable,
                    max_bed=args.max_bed,
                    overhang_deg=args.overhang_deg,
                    max_overhang_area=args.max_overhang_area,
                    max_unsupported_ceiling=args.max_unsupported_ceiling,
                    min_wall=args.min_wall,
                    material=args.material,
                    density=args.density,
                )
                geometry = {"ok": len(g_failures) == 0, "path": str(stl), **report, "failures": g_failures}
                failures.extend(g_failures)
                if g_failures:
                    geom_rc = 1
                bbox_str = _bbox_line_from_report(report)
                mesh = geometry_report.load_single_mesh(str(stl))

                if args.heatmap:
                    hm = outdir / f"{base}_heatmap.png"
                    try:
                        mesh_diag.render_heatmap(
                            mesh, str(hm), width=700, height=700, overhang_deg=args.overhang_deg
                        )
                        outputs.append(str(hm))
                    except Exception as exc:
                        warnings.append(f"heatmap render failed: {exc}")

                if args.bed_map:
                    bm = outdir / f"{base}_bedmap.png"
                    try:
                        mesh_diag.render_bed_map(mesh, str(bm), width=700, height=700)
                        outputs.append(str(bm))
                    except Exception as exc:
                        warnings.append(f"bed-map render failed: {exc}")

                if not args.no_render:
                    render_ok = False
                    render_out = None
                    try:
                        if args.do_all6:
                            render_out = _render_montage(
                                base, outdir, scad, stl, bbox_str,
                                "iso,front,back,right,left,bottom", "views6", "3x2",
                                tmp_dir, defines=args.defines, force_scad=args.force_scad,
                                meta=meta, imgsize=imgsize,
                            )
                            render_ok = True
                        elif args.do_all:
                            render_out = _render_montage(
                                base, outdir, scad, stl, bbox_str,
                                "iso,front,top,right", "views", "2x2",
                                tmp_dir, defines=args.defines, force_scad=args.force_scad,
                                meta=meta, imgsize=imgsize,
                            )
                            render_ok = True
                        elif args.views:
                            views = [v.strip() for v in args.views.split(",") if v.strip()]
                            render_out = _render_montage(
                                base, outdir, scad, stl, bbox_str,
                                args.views, "views", compute_tile(len(views)),
                                tmp_dir, defines=args.defines, force_scad=args.force_scad,
                                meta=meta, imgsize=imgsize,
                            )
                            render_ok = True
                        else:
                            if args.view not in VIEW_ROT:
                                die(f"inspect: unknown view '{args.view}'")
                            rsrc, is_wrap = _prepare_render_src(
                                scad, stl, tmp_dir, force_scad=args.force_scad,
                                meta=meta, defines=args.defines,
                            )
                            out_png = outdir / f"{base}_{args.view}.png"
                            rproc = _render_png(
                                rsrc, out_png, VIEW_ROT[args.view],
                                defines=args.defines, is_wrapper=is_wrap, imgsize=imgsize,
                            )
                            if rproc.returncode == 0 and out_png.is_file():
                                _overlay_text(out_png, f"bbox  {bbox_str} mm")
                                render_out = out_png
                                render_ok = True
                    except Exception:
                        render_ok = False

                    if render_ok and render_out is not None:
                        outputs.append(str(render_out))
                    else:
                        warnings.append("OpenSCAD GL render unavailable; fell back to zero-GL diagnostics")
                        if fallback_diag:
                            if not args.heatmap:
                                hm_fb = outdir / f"{base}_heatmap.png"
                                try:
                                    mesh_diag.render_heatmap(
                                        mesh, str(hm_fb), width=700, height=700, overhang_deg=args.overhang_deg
                                    )
                                    outputs.append(str(hm_fb))
                                except Exception as exc:
                                    warnings.append(f"fallback heatmap render failed: {exc}")
                            if not args.bed_map:
                                bm_fb = outdir / f"{base}_bedmap.png"
                                try:
                                    mesh_diag.render_bed_map(mesh, str(bm_fb), width=700, height=700)
                                    outputs.append(str(bm_fb))
                                except Exception as exc:
                                    warnings.append(f"fallback bed-map render failed: {exc}")
            except Exception as exc:
                geom_rc = 1
                failures.append(f"geometry report failed: {exc}")
        elif build_rc != 0 and not failures:
            failures.append(f"openscad build failed (rc={build_rc})")

    ok = (build_rc == 0) and (geom_rc == 0) and (len(failures) == 0)
    payload = {
        "ok": ok,
        "project": args.name,
        "tag": args.tag,
        "defines": list(args.defines),
        "render_time_ms": render_time_ms,
        "echo": echoes,
        "warnings": warnings,
        "geometry": geometry,
        "outputs": outputs,
        "failures": failures,
    }
    if args.emit_json:
        print(json.dumps(payload, indent=2))
    else:
        status = "PASS" if ok else "FAIL"
        t_str = f"{render_time_ms} ms" if render_time_ms is not None else "n/a"
        tag_s = f" ({args.tag})" if args.tag else ""
        print(f"Inspect {args.name}{tag_s}: {status}  [{t_str}]")
        if geometry:
            b = geometry["bbox_mm"]
            bed = geometry["bed_contact"]
            oh = geometry["overhangs"]
            bs = geometry.get("bed_stability")
            print(f"  bbox     : {b['x']:.2f} x {b['y']:.2f} x {b['z']:.2f} mm  (z_min={bed['z_min']:.2f})")
            print(
                f"  manifold : watertight={geometry['is_watertight']} "
                f"winding={geometry['is_winding_consistent']} "
                f"bodies={geometry['body_count']} euler={geometry['euler_number']}"
            )
            print(
                f"  mass/vol : {geometry['volume_mm3']:.1f} mm^3 "
                f"(~{geometry['est_mass_g']:.2f} g {geometry['est_mass_material']})"
            )
            print(
                f"  bed/oh   : bed={bed['contact_area_mm2']:.1f} mm^2  "
                f"overhang={oh['area_mm2']:.1f} mm^2 "
                f"(bridges {oh['bridge_area_mm2']:.1f}, unsupported {oh['unsupported_ceiling_area_mm2']:.1f} mm^2)"
            )
            if bs is not None:
                print(
                    f"  stability: stable={bs['stable']} margin={bs['hull_margin_mm']:.2f} mm"
                )
        for ec in echoes:
            print(f"  ECHO     : {ec}")
        for w in warnings:
            print(f"  WARN     : {w}")
        for o in outputs:
            print(f"  output   : {o}")
        for fl in failures:
            print(f"  FAIL     : {fl}")
    return 0 if ok else 1


def cmd_verify(root, argv):
    p = argparse.ArgumentParser(prog="scad verify")
    p.add_argument("name")
    p.add_argument("--json", dest="emit_json", action="store_true")
    p.add_argument("--expect-empty", action="store_true")
    p.add_argument("--all-parts", action="store_true")
    p.add_argument("--no-strict", action="store_true")
    p.add_argument("--strict", action="store_true")
    _add_common_verify_args(p)
    args = p.parse_args(argv)

    if args.tag:
        validate_name(args.tag, "--tag")
    if args.all_parts:
        return scad_check.run_project_checks(
            root / "projects" / args.name,
            include_sweeps=False,
            allow_warnings=args.allow_warnings,
            emit_json=args.emit_json,
        )

    scad = project_scad(root, args.name)
    outdir = project_outdir(root, args.name)
    meta = _load_project_meta_safe(root, args.name)
    base = f"{args.name}_{args.tag}" if args.tag else args.name
    stl = outdir / f"{base}.stl"

    if args.expect_empty and stl.exists():
        stl.unlink()

    proc = _build_stl(scad, stl, defines=args.defines, allow_warnings=args.allow_warnings)
    err_txt = proc.stderr or ""

    if args.expect_empty:
        is_empty = (not stl.exists() or stl.stat().st_size == 0) and "Current top level object is empty" in err_txt
        if is_empty:
            if args.emit_json:
                print(json.dumps({"ok": True, "empty": True, "scad": str(scad), "failures": []}, indent=2))
            else:
                print(f"OK: empty geometry as expected ({scad})")
            return 0
        if stl.exists() and stl.stat().st_size > 0:
            if args.emit_json:
                rep, _ = _run_report_on_stl(stl, meta=meta, strict=False, material=args.material, density=args.density)
                print(json.dumps({
                    "ok": False, "empty": False, "path": str(stl), **rep,
                    "failures": ["expected empty geometry, but mesh was produced"],
                }, indent=2))
            else:
                print("FAILED: expected empty geometry, but mesh was produced (collision!):", file=sys.stderr)
                rep, _ = _run_report_on_stl(stl, meta=meta, strict=False, material=args.material, density=args.density)
                print(geometry_report.human(str(stl), rep, ["expected empty geometry"]), file=sys.stderr)
            return 1
        if args.emit_json:
            print(json.dumps({
                "ok": False, "empty": False, "scad": str(scad),
                "error": err_txt.strip(), "failures": [err_txt.strip() or "openscad failed"],
            }, indent=2))
        else:
            print(err_txt, file=sys.stderr)
            print(f"FAILED: expected empty object, but OpenSCAD failed (rc={proc.returncode})", file=sys.stderr)
        return 1

    if proc.returncode != 0:
        if args.emit_json:
            print(json.dumps({
                "ok": False, "path": str(scad),
                "error": err_txt.strip(), "failures": [err_txt.strip() or "openscad failed"],
            }, indent=2))
        else:
            print(err_txt, file=sys.stderr)
        return 1

    if not args.emit_json:
        for ln in err_txt.splitlines():
            if ln.startswith(("ECHO:", "WARNING:", "ERROR:")):
                print(ln, file=sys.stderr)

    report, failures = _run_report_on_stl(
        stl,
        meta=meta,
        strict=not args.no_strict,
        expect_bodies=args.expect_bodies,
        expect_euler=args.expect_euler,
        expect_z0=args.expect_z0,
        expect_stable=args.expect_stable,
        max_bed=args.max_bed,
        overhang_deg=args.overhang_deg,
        max_overhang_area=args.max_overhang_area,
        max_unsupported_ceiling=args.max_unsupported_ceiling,
        min_wall=args.min_wall,
        material=args.material,
        density=args.density,
    )
    if args.emit_json:
        print(json.dumps({"ok": len(failures) == 0, "path": str(stl), **report, "failures": failures}, indent=2))
    else:
        print(geometry_report.human(str(stl), report, failures))
    return 1 if failures else 0


def cmd_check(root, argv):
    p = argparse.ArgumentParser(prog="scad check")
    p.add_argument("target", nargs="?", default="--all")
    p.add_argument("--all", dest="do_all", action="store_true")
    p.add_argument("--jobs", type=int, default=None)
    p.add_argument("--allow-warnings", action="store_true")
    p.add_argument("--json", dest="emit_json", action="store_true")
    args = p.parse_args(argv)

    if args.do_all or args.target == "--all":
        names = discover_projects(root)
        if not names:
            print("(no projects)")
            return 0
        rc = 0
        for name in names:
            if scad_check.run_project_checks(
                root / "projects" / name,
                jobs=args.jobs,
                allow_warnings=args.allow_warnings,
                emit_json=args.emit_json,
            ) != 0:
                rc = 1
        return rc

    validate_name(args.target)
    return scad_check.run_project_checks(
        root / "projects" / args.target,
        jobs=args.jobs,
        allow_warnings=args.allow_warnings,
        emit_json=args.emit_json,
    )


def cmd_sweep(root, argv):
    p = argparse.ArgumentParser(prog="scad sweep")
    p.add_argument("name")
    p.add_argument("--sweep", dest="sweep_spec", required=True)
    p.add_argument("--json", dest="emit_json", action="store_true")
    p.add_argument("--expect-empty", action="store_true")
    p.add_argument("--jobs", type=int, default=None)
    _add_common_verify_args(p)
    args = p.parse_args(argv)

    if "=" not in args.sweep_spec:
        die("sweep: --sweep must be var=v1,v2,...")
    var, vals_csv = args.sweep_spec.split("=", 1)
    values = [v.strip() for v in vals_csv.split(",") if v.strip()]
    if not values:
        die("sweep: no sweep values provided", code=2)

    scad = project_scad(root, args.name)
    meta = _load_project_meta_safe(root, args.name)
    workers = max(1, min(args.jobs or scad_check.default_jobs(), len(values)))

    def _run_val(idx_val):
        idx, val = idx_val
        stl = tmp_dir / f"sw_{idx}.stl"
        summary = tmp_dir / f"sw_{idx}.json"
        defs = [*args.defines, f"{var}={val}"]
        proc = _build_stl(scad, stl, defines=defs, allow_warnings=args.allow_warnings, summary_file=summary)
        time_ms = None
        if summary.is_file():
            try:
                time_ms = json.loads(summary.read_text(encoding="utf-8")).get("time", {}).get("total")
            except Exception:
                pass
        if args.expect_empty:
            ok = (not stl.exists() or stl.stat().st_size == 0) and "Current top level object is empty" in (proc.stderr or "")
            return {
                "value": val, "ok": ok, "empty": ok, "time_ms": time_ms,
                "failures": [] if ok else ["expected empty geometry"],
            }
        if proc.returncode != 0 or not stl.is_file():
            errs = [ln.strip() for ln in (proc.stderr or "").splitlines() if "ERROR" in ln or "WARNING" in ln]
            return {
                "value": val, "ok": False, "time_ms": time_ms,
                "failures": errs or [f"openscad rc={proc.returncode}"],
            }
        report, failures = _run_report_on_stl(
            stl,
            meta=meta,
            strict=True,
            expect_bodies=args.expect_bodies,
            expect_euler=args.expect_euler,
            expect_z0=args.expect_z0,
            expect_stable=args.expect_stable,
            max_bed=args.max_bed,
            overhang_deg=args.overhang_deg,
            max_overhang_area=args.max_overhang_area,
            max_unsupported_ceiling=args.max_unsupported_ceiling,
            min_wall=args.min_wall,
            material=args.material,
            density=args.density,
        )
        return {
            "value": val,
            "ok": len(failures) == 0,
            "bbox_mm": report["bbox_mm"],
            "z_min": report["bed_contact"]["z_min"],
            "bodies": report["body_count"],
            "overhang_mm2": report["overhangs"]["area_mm2"],
            "time_ms": time_ms,
            "failures": failures,
        }

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
            rows = list(ex.map(_run_val, list(enumerate(values))))

    all_ok = all(r["ok"] for r in rows)
    if args.emit_json:
        print(json.dumps({"ok": all_ok, "project": args.name, "var": var, "results": rows}, indent=2))
    else:
        print(f"Sweep {args.name} ({var}):")
        print(f"  {'value':<12} {'status':<6} {'bbox (mm)':<20} {'z_min':>7} {'bodies':>6} {'oh_mm2':>9} {'time':>7}")
        for r in rows:
            st = "PASS" if r["ok"] else "FAIL"
            t_s = f"{r['time_ms']}ms" if r.get("time_ms") is not None else "-"
            if r.get("bbox_mm"):
                b = r["bbox_mm"]
                bb = f"{b['x']:.1f}x{b['y']:.1f}x{b['z']:.1f}"
                print(
                    f"  {r['value']:<12} {st:<6} {bb:<20} {r['z_min']:>7.2f} "
                    f"{str(r['bodies']):>6} {r['overhang_mm2']:>9.1f} {t_s:>7}"
                )
            else:
                extra = "empty" if r.get("empty") else "; ".join(r.get("failures", []))
                print(f"  {r['value']:<12} {st:<6} {extra} ({t_s})")
            if not r["ok"] and r.get("bbox_mm") and r.get("failures"):
                print(f"               -> {'; '.join(r['failures'])}")
    return 0 if all_ok else 1


def _boolean_diff_volume(a_stl, b_stl, out_stl, tmp_dir):
    """Return volume (mm^3) of Manifold difference(a, b); 0.0 when empty."""
    scad = Path(tmp_dir) / f"diff_{out_stl.stem}.scad"
    scad.write_text(
        f'difference() {{\n  import("{Path(a_stl).resolve().as_posix()}");\n'
        f'  import("{Path(b_stl).resolve().as_posix()}");\n}}\n',
        encoding="utf-8",
    )
    proc = _build_stl(scad, out_stl, allow_warnings=True)
    if (not out_stl.exists() or out_stl.stat().st_size == 0) and "Current top level object is empty" in (proc.stderr or ""):
        return 0.0
    if proc.returncode != 0 or not out_stl.is_file():
        return None
    try:
        m = geometry_report.load_single_mesh(str(out_stl))
        return round(float(abs(m.volume)), 2)
    except Exception:
        return None


def cmd_diff(root, argv):
    p = argparse.ArgumentParser(prog="scad diff")
    p.add_argument("name")
    p.add_argument("ref", nargs="?", default="HEAD")
    p.add_argument("--view", default="iso")
    p.add_argument("--heatmap", action="store_true")
    p.add_argument("--json", dest="emit_json", action="store_true")
    p.add_argument("--allow-warnings", action="store_true")
    p.add_argument("-D", "--define", dest="defines", action="append", default=[])
    p.add_argument("--tag", default="")
    args = p.parse_args(argv)

    if args.tag:
        validate_name(args.tag, "--tag")
    if args.view not in VIEW_ROT:
        die(f"diff: unknown view '{args.view}'")

    scad = project_scad(root, args.name)
    outdir = project_outdir(root, args.name)
    meta = _load_project_meta_safe(root, args.name)
    base = f"{args.name}_{args.tag}" if args.tag else args.name

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        before_dir = tmp_dir / "before"
        before_dir.mkdir()

        paths_to_archive = [f"projects/{args.name}"]
        has_lib_in_ref = subprocess.run(
            ["git", "-C", str(root), "cat-file", "-e", f"{args.ref}:lib"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        ).returncode == 0
        if has_lib_in_ref:
            paths_to_archive.append("lib")

        arch = subprocess.run(
            ["git", "-C", str(root), "archive", args.ref, *paths_to_archive],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )
        if arch.returncode != 0:
            die(f"diff: could not extract {paths_to_archive} at '{args.ref}': {arch.stderr.decode(errors='replace').strip()}")

        tar_path = tmp_dir / "ref.tar"
        tar_path.write_bytes(arch.stdout)
        with tarfile.open(tar_path) as tf:
            tf.extractall(before_dir, filter="data")

        before_scad = before_dir / "projects" / args.name / f"{args.name}.scad"
        if not before_scad.is_file():
            die(f"diff: projects/{args.name}/{args.name}.scad not found at '{args.ref}'")
        before_lib = (before_dir / "lib") if has_lib_in_ref and (before_dir / "lib").is_dir() else None

        before_stl = tmp_dir / "before.stl"
        after_stl = tmp_dir / "after.stl"

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
            fb = ex.submit(
                _build_stl, before_scad, before_stl,
                defines=args.defines, allow_warnings=args.allow_warnings, extra_openscadpath=before_lib,
            )
            fa = ex.submit(
                _build_stl, scad, after_stl,
                defines=args.defines, allow_warnings=args.allow_warnings,
            )
            pb, pa = fb.result(), fa.result()

        if pb.returncode != 0 or not before_stl.is_file():
            die(f"diff: before build failed:\n{pb.stderr or pb.stdout}")
        if pa.returncode != 0 or not after_stl.is_file():
            die(f"diff: after build failed:\n{pa.stderr or pa.stdout}")

        b_rep, _ = _run_report_on_stl(before_stl, meta=meta, strict=False)
        a_rep, _ = _run_report_on_stl(after_stl, meta=meta, strict=False)

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
            f_add = ex.submit(_boolean_diff_volume, after_stl, before_stl, tmp_dir / "added.stl", tmp_dir)
            f_rem = ex.submit(_boolean_diff_volume, before_stl, after_stl, tmp_dir / "removed.stl", tmp_dir)
            added_mm3, removed_mm3 = f_add.result(), f_rem.result()

        # Visual diff using shared orthographic camera from the union bounding box.
        img_b = tmp_dir / "before.png"
        img_a = tmp_dir / "after.png"
        img_d = tmp_dir / "pdiff.png"
        out_png = outdir / f"{base}_diff.png"
        used_mode = "heatmap" if args.heatmap else "gl"

        if used_mode == "gl":
            b_lo, b_hi = b_rep["bbox_min"], b_rep["bbox_max"]
            a_lo, a_hi = a_rep["bbox_min"], a_rep["bbox_max"]
            umin = [min(b_lo[k], a_lo[k]) for k in ("x", "y", "z")]
            umax = [max(b_hi[k], a_hi[k]) for k in ("x", "y", "z")]
            ctr = [(umin[i] + umax[i]) * 0.5 for i in range(3)]
            diag = math.sqrt(sum((umax[i] - umin[i]) ** 2 for i in range(3)))
            dist = max(diag * 2.5, 10.0)
            shared_cam = f"{ctr[0]:.3f},{ctr[1]:.3f},{ctr[2]:.3f},{VIEW_ROT[args.view]},{dist:.3f}"

            wb = tmp_dir / "wb.scad"
            wa = tmp_dir / "wa.scad"
            wb.write_text(f'import("{before_stl.as_posix()}");\n', encoding="utf-8")
            wa.write_text(f'import("{after_stl.as_posix()}");\n', encoding="utf-8")

            rb = _render_png(wb, img_b, VIEW_ROT[args.view], is_wrapper=True, camera=shared_cam)
            ra = _render_png(wa, img_a, VIEW_ROT[args.view], is_wrapper=True, camera=shared_cam)
            if rb.returncode != 0 or ra.returncode != 0 or not img_b.is_file() or not img_a.is_file():
                print("scad: OpenSCAD GL render unavailable; using zero-GL heatmap diff", file=sys.stderr)
                used_mode = "heatmap"

        if used_mode == "heatmap":
            mesh_b = geometry_report.load_single_mesh(str(before_stl))
            mesh_a = geometry_report.load_single_mesh(str(after_stl))
            mesh_diag.render_heatmap(mesh_b, str(img_b), width=500, height=500)
            mesh_diag.render_heatmap(mesh_a, str(img_a), width=500, height=500)

        subprocess.run(
            ["magick", "compare", "-metric", "AE", str(img_b), str(img_a), str(img_d)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        subprocess.run(
            [
                "montage",
                "-font", FONT, "-pointsize", "16", "-background", "white",
                "-tile", "3x1", "-geometry", "+6+6", "-border", "1", "-bordercolor", "#888888",
                "-label", f"BEFORE ({args.ref})", str(img_b),
                "-label", "AFTER (worktree)", str(img_a),
                "-label", "DIFF", str(img_d),
                str(out_png),
            ],
            check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )

    payload = {
        "project": args.name,
        "ref": args.ref,
        "lib_archived": has_lib_in_ref,
        "before": b_rep,
        "after": a_rep,
        "added_mm3": added_mm3,
        "removed_mm3": removed_mm3,
        "output": str(out_png),
        "mode": used_mode,
    }
    if args.emit_json:
        print(json.dumps(payload, indent=2))
    else:
        def _fmt_delta(label, bv, av, unit=""):
            d = av - bv
            pct = f" ({d / bv * 100.0:+.1f}%)" if abs(bv) > 1e-9 else ""
            print(f"  {label:<20}: {bv:.2f} -> {av:.2f} {unit}  [delta {d:+.2f}{pct}]")

        mat = a_rep["est_mass_material"]
        print(f"Diff {args.name}: {args.ref} -> working tree")
        bb, ab = b_rep["bbox_mm"], a_rep["bbox_mm"]
        print(
            f"  {'bbox (mm)':<20}: {bb['x']:.2f}x{bb['y']:.2f}x{bb['z']:.2f} -> "
            f"{ab['x']:.2f}x{ab['y']:.2f}x{ab['z']:.2f}"
        )
        _fmt_delta("volume", b_rep["volume_mm3"], a_rep["volume_mm3"], "mm^3")
        _fmt_delta(f"est. mass ({mat})", b_rep["est_mass_g"], a_rep["est_mass_g"], "g")
        if added_mm3 is not None or removed_mm3 is not None:
            print(f"  {'boolean vol delta':<20}: +{added_mm3 if added_mm3 is not None else 'n/a'} / -{removed_mm3 if removed_mm3 is not None else 'n/a'} mm^3")
        _fmt_delta("triangles", b_rep["triangle_count"], a_rep["triangle_count"], "")
        _fmt_delta("bed contact", b_rep["bed_contact"]["contact_area_mm2"], a_rep["bed_contact"]["contact_area_mm2"], "mm^2")
        _fmt_delta("overhang area", b_rep["overhangs"]["area_mm2"], a_rep["overhangs"]["area_mm2"], "mm^2")
        print(out_png)
    return 0


def cmd_build(root, argv):
    p = argparse.ArgumentParser(prog="scad build")
    p.add_argument("target", nargs="?", default="")
    p.add_argument("--all", dest="do_all", action="store_true")
    p.add_argument("--tag", default="")
    p.add_argument("--allow-warnings", action="store_true")
    p.add_argument("--jobs", type=int, default=None)
    p.add_argument("-D", "--define", dest="defines", action="append", default=[])
    args = p.parse_args(argv)

    if args.tag:
        validate_name(args.tag, "--tag")
    if args.do_all or args.target == "--all":
        names = discover_projects(root)
        if not names:
            return 0
    elif args.target:
        names = [args.target]
    else:
        die("usage: scad build <name|--all> [-D name=value]... [--tag t] [--jobs N]")

    tasks = []
    for name in names:
        scad = project_scad(root, name)
        outdir = project_outdir(root, name)
        base = f"{name}_{args.tag}" if args.tag else name
        tasks.append((name, base, scad, outdir, list(args.defines)))
        if not args.defines and not args.tag:
            meta = _load_project_meta_safe(root, name)
            for part in meta.get("parts", []):
                if part.get("render_only"):
                    continue
                validate_name(part["name"], "part name")
                tasks.append((name, f"{name}-{part['name']}", scad, outdir, list(part["defines"])))

    def _run_task(t):
        name, base, scad, outdir, defs = t
        stl = outdir / f"{base}.stl"
        mf3 = outdir / f"{base}.3mf"
        ps = _build_stl(scad, stl, defines=defs, allow_warnings=args.allow_warnings)
        if ps.returncode != 0:
            return name, base, False, ps.stderr or ps.stdout
        pm = _build_3mf(scad, mf3, defines=defs, allow_warnings=args.allow_warnings)
        if pm.returncode != 0:
            return name, base, False, pm.stderr or pm.stdout
        return name, base, True, f"built {stl} and {mf3}"

    workers = max(1, min(args.jobs or scad_check.default_jobs(), len(tasks)))
    rc = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
        for name, base, ok, msg in ex.map(_run_task, tasks):
            if ok:
                print(msg)
            else:
                print(f"scad: FAILED to build '{base}':\n{msg}", file=sys.stderr)
                rc = 1
    return rc


def cmd_docs(_root, argv):
    if not argv:
        die("usage: scad docs <query> [--examples] [--list] [--file MOD] [--json] [--all]")
    return bosl2_docs.main(argv)


def cmd_validate(root, argv):
    p = argparse.ArgumentParser(prog="scad validate")
    p.add_argument("target", nargs="?", default="--all")
    p.add_argument("--all", dest="do_all", action="store_true")
    args = p.parse_args(argv)

    names = discover_projects(root) if (args.do_all or args.target == "--all") else [args.target]
    rc = 0
    for name in names:
        validate_name(name)
        pdir = root / "projects" / name
        if not pdir.is_dir():
            die(f"no such project '{name}'")
        if project_meta.main([str(pdir), "--check"]) != 0:
            rc = 1
    return rc


def cmd_index(root, argv):
    p = argparse.ArgumentParser(prog="scad index")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--write", action="store_true")
    g.add_argument("--check", action="store_true")
    args = p.parse_args(argv)
    mode = "write" if args.write else "check"

    readme = root / "README.md"
    start_m = "<!-- projects:start -->"
    end_m = "<!-- projects:end -->"
    entries = []
    for name in discover_projects(root):
        pdir = root / "projects" / name
        meta = _load_project_meta_safe(root, name)
        desc = (meta.get("description") or "").strip()
        if not desc and (pdir / "README.md").is_file():
            desc = project_meta.readme_first_paragraph(pdir)
        entries.append(f"- **[{name}](projects/{name}/)** — {desc}" if desc else f"- **[{name}](projects/{name}/)**")

    block = start_m + "\n" + "\n".join(entries) + "\n" + end_m
    if not readme.is_file():
        print("error: README.md not found", file=sys.stderr)
        return 1
    content = readme.read_text(encoding="utf-8")
    pat = re.compile(re.escape(start_m) + r".*?" + re.escape(end_m), re.DOTALL)
    if not pat.search(content):
        print(f"error: README.md missing {start_m} ... {end_m} markers", file=sys.stderr)
        return 1
    updated = pat.sub(block, content)
    if mode == "write":
        readme.write_text(updated, encoding="utf-8")
        print(f"Updated README.md with {len(entries)} project(s).")
        return 0
    if content != updated:
        print("error: README.md project index is out of date; run: scad index --write", file=sys.stderr)
        return 1
    print(f"README.md project index up to date ({len(entries)} projects).")
    return 0


def cmd_slice(root, argv):
    p = argparse.ArgumentParser(prog="scad slice")
    p.add_argument("name")
    p.add_argument("--tag", default="")
    p.add_argument("--json", dest="emit_json", action="store_true")
    p.add_argument("-D", "--define", dest="defines", action="append", default=[])
    args = p.parse_args(argv)

    if args.tag:
        validate_name(args.tag, "--tag")
    slicer = shutil.which("prusa-slicer") or shutil.which("orca-slicer")
    if not slicer:
        die("no slicer found on PATH (enter 'nix develop .#slicer' for prusa-slicer)")
    slicer_name = Path(slicer).name

    scad = project_scad(root, args.name)
    outdir = project_outdir(root, args.name)
    meta = _load_project_meta_safe(root, args.name)
    base = f"{args.name}_{args.tag}" if args.tag else args.name
    stl = outdir / f"{base}.stl"
    extra_flags = slicer_flags_from_print(meta.get("print", {}))

    proc = _build_stl(scad, stl, defines=args.defines)
    if proc.returncode != 0 or not stl.is_file():
        die(f"slice: OpenSCAD build failed:\n{proc.stderr or proc.stdout}")

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        gcode = tmp_dir / f"{base}.gcode"
        if "prusa-slicer" in slicer_name:
            scmd = [slicer, *extra_flags, "--export-gcode", "--output", str(gcode), str(stl)]
        else:
            scmd = [slicer, "--slice", "0", "--outputdir", str(tmp_dir), str(stl)]
        sproc = subprocess.run(scmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if "prusa-slicer" not in slicer_name:
            found = list(tmp_dir.glob("*.gcode"))
            gcode = found[0] if found else gcode
        if sproc.returncode != 0 or not gcode.is_file():
            die(f"slicer produced no gcode:\n{sproc.stderr or sproc.stdout}")

        text = gcode.read_text(encoding="utf-8", errors="replace")
        est_time = re.search(r"estimated printing time.*=\s*(.+)", text, re.IGNORECASE)
        est_grams = re.search(r"filament used \[g\]\s*=\s*([0-9.]+)", text, re.IGNORECASE)
        est_mm = re.search(r"filament used \[mm\]\s*=\s*([0-9.]+)", text, re.IGNORECASE)

    payload = {
        "project": args.name,
        "slicer": slicer_name,
        "flags": extra_flags,
        "print_time": est_time.group(1).strip() if est_time else None,
        "filament_g": float(est_grams.group(1)) if est_grams else None,
        "filament_mm": float(est_mm.group(1)) if est_mm else None,
    }
    if args.emit_json:
        print(json.dumps(payload, indent=2))
    else:
        print(f"Slice summary ({slicer_name}): {args.name}")
        if extra_flags:
            print(f"  flags       : {' '.join(extra_flags)}")
        print(f"  print time  : {payload['print_time'] or 'unknown'}")
        print(f"  filament (g): {payload['filament_g'] if payload['filament_g'] is not None else 'unknown'}")
        if payload["filament_mm"] is not None:
            print(f"  filament mm : {payload['filament_mm']}")
    return 0


def cmd_clean(root, argv):
    p = argparse.ArgumentParser(prog="scad clean")
    p.add_argument("target", nargs="?", default="--all")
    p.add_argument("--all", dest="do_all", action="store_true")
    args = p.parse_args(argv)

    names = discover_projects(root) if (args.do_all or args.target == "--all") else [args.target]
    total = 0
    for name in names:
        validate_name(name)
        outdir = root / "projects" / name / "output"
        if not outdir.is_dir():
            continue
        removed = 0
        for item in list(outdir.iterdir()):
            if item.is_dir():
                shutil.rmtree(item)
            else:
                item.unlink()
            removed += 1
        total += removed
        print(f"cleaned {name}: removed {removed} item(s) from {outdir}")
    if not names:
        print("(no projects)")
    elif len(names) > 1:
        print(f"total removed: {total}")
    return 0


def cmd_site(root, argv):
    p = argparse.ArgumentParser(prog="scad site")
    p.add_argument("--serve", action="store_true")
    p.add_argument("--skip-render", action="store_true")
    p.add_argument("--placeholder-images", action="store_true")
    p.add_argument("--force", action="store_true")
    p.add_argument("--artifacts", default="")
    p.add_argument("--jobs", default="")
    args = p.parse_args(argv)

    repo = os.environ.get("SCAD_REPO", "")
    if not repo and shutil.which("git"):
        res = subprocess.run(
            ["git", "-C", str(root), "remote", "get-url", "origin"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
        )
        if res.returncode == 0:
            url = res.stdout.strip().removesuffix(".git")
            if url.startswith("git@github.com:"):
                repo = url[len("git@github.com:"):]
            elif url.startswith("https://github.com/"):
                repo = url[len("https://github.com/"):]

    cmd = [
        sys.executable,
        str(_SCRIPT_DIR / "site_assets.py"),
        "--root", str(root),
        "--manifest", str(root / "site" / ".generated" / "manifest.json"),
    ]
    if repo:
        cmd.extend(["--repo", repo])
    if args.skip_render:
        cmd.append("--skip-render")
    if args.placeholder_images:
        cmd.append("--placeholder-images")
    if args.force:
        cmd.append("--force")
    if args.artifacts:
        cmd.extend(["--artifacts", args.artifacts])
    if args.jobs:
        cmd.extend(["--jobs", str(args.jobs)])

    res = subprocess.run(cmd)
    if res.returncode != 0:
        return res.returncode

    pnpm = shutil.which("pnpm")
    if not pnpm:
        die("site: pnpm not found on PATH (enter 'nix develop')")
    site_dir = root / "site"
    if not (site_dir / "node_modules").is_dir():
        r = subprocess.run([pnpm, "--dir", str(site_dir), "install", "--frozen-lockfile"])
        if r.returncode != 0:
            return r.returncode
    action = "dev" if args.serve else "build"
    return subprocess.run([pnpm, "--dir", str(site_dir), "run", action]).returncode


def cmd_list(root, _argv):
    names = discover_projects(root)
    if not names:
        print("(no projects yet — create one with: scad new <name>)")
    else:
        for n in names:
            print(n)
    return 0


COMMANDS = {
    "new": cmd_new,
    "inspect": cmd_inspect,
    "render": cmd_render,
    "verify": cmd_verify,
    "check": cmd_check,
    "sweep": cmd_sweep,
    "diff": cmd_diff,
    "build": cmd_build,
    "docs": cmd_docs,
    "bosl2": cmd_docs,
    "validate": cmd_validate,
    "index": cmd_index,
    "site": cmd_site,
    "slice": cmd_slice,
    "clean": cmd_clean,
    "list": cmd_list,
    "ls": cmd_list,
}


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("help", "-h", "--help"):
        print(HELP_TEXT, end="")
        return 0
    cmd, rest = argv[0], argv[1:]
    fn = COMMANDS.get(cmd)
    if fn is None:
        die(f"unknown command '{cmd}' (try: scad help)")
    root = find_root()
    _ensure_local_lib(root)
    return fn(root, rest)


if __name__ == "__main__":
    sys.exit(main())
