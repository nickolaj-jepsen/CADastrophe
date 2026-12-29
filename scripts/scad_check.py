#!/usr/bin/env python3
"""Shared parallel check runner for CADastrophe projects.

Used by both `flake.nix` (`nix flake check`) and `scad check` / `scad verify --all-parts`
so validation, part/check/sweep execution, and prebuilt STL reuse never drift.

Usage:
    scad_check.py PROJECT_DIR [--prebuilt-dir DIR] [--jobs N] [--no-sweeps] [--allow-warnings] [--json]
"""
import argparse
import concurrent.futures
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

import geometry_report  # noqa: E402
import project_meta  # noqa: E402

ERROR_LINE = re.compile(r"^[A-Z-]*ERROR:", re.MULTILINE)


def default_jobs():
    nix_cores = os.environ.get("NIX_BUILD_CORES")
    if nix_cores:
        try:
            n = int(nix_cores)
            if n > 0:
                return min(n, 8)
        except ValueError:
            pass
    return max(1, min(os.cpu_count() or 4, 6))


def _headless_env():
    env = dict(os.environ)
    env.pop("DISPLAY", None)
    env.pop("WAYLAND_DISPLAY", None)
    env["QT_QPA_PLATFORM"] = "offscreen"
    return env


def _safe_filename(label):
    out = []
    for ch in label:
        out.append(ch if ch.isalnum() or ch in ("-", "_", ".") else "_")
    return "".join(out)


def rendered_empty(stl, stderr):
    """True if OpenSCAD ran to the end and drew nothing. It calls the object empty after an error too."""
    stl = Path(stl)
    return (
        (not stl.exists() or stl.stat().st_size == 0)
        and "Current top level object is empty" in stderr
        and not ERROR_LINE.search(stderr)
    )


def _sweep_define(var, val):
    if isinstance(val, str):
        return f'{var}="{val}"'
    return f"{var}={val}"


def _build_cases(name, meta, prebuilt_dir, include_sweeps):
    default_bed = meta.get("print", {}).get("max_bed")
    cases = []

    checks = meta.get("checks", [])
    has_default_check = any(not c.get("defines") for c in checks)
    if not has_default_check:
        prebuilt = (prebuilt_dir / f"{name}.stl") if prebuilt_dir else None
        cases.append({
            "label": "default",
            "defines": [],
            "spec": {"max_bed": default_bed} if default_bed else {},
            "prebuilt_stl": prebuilt if (prebuilt and prebuilt.is_file()) else None,
        })

    for part in meta.get("parts", []):
        prebuilt = (prebuilt_dir / f"{name}-{part['name']}.stl") if prebuilt_dir else None
        cases.append({
            "label": f"part:{part['name']}",
            "defines": list(part.get("defines", [])),
            "spec": dict(part),
            "prebuilt_stl": prebuilt if (prebuilt and prebuilt.is_file()) else None,
        })

    for chk in checks:
        defines = list(chk.get("defines", []))
        prebuilt = None
        if not defines and prebuilt_dir and not chk.get("expect_empty"):
            cand = prebuilt_dir / f"{name}.stl"
            if cand.is_file():
                prebuilt = cand
        cases.append({
            "label": f"check:{chk['name']}",
            "defines": defines,
            "spec": dict(chk),
            "prebuilt_stl": prebuilt,
        })

    if include_sweeps:
        for sw in meta.get("sweeps", []):
            var = sw["var"]
            base_defs = list(sw.get("defines", []))
            for val in sw["values"]:
                cases.append({
                    "label": f"sweep:{sw['name']}[{var}={val}]",
                    "defines": [*base_defs, _sweep_define(var, val)],
                    "spec": dict(sw),
                    "prebuilt_stl": None,
                })

    return cases


def _run_case(case, scad_path, tmp_dir, default_bed, material, allow_warnings):
    label = case["label"]
    defines = case["defines"]
    spec = case["spec"]
    prebuilt_stl = case.get("prebuilt_stl")
    expect_empty = bool(spec.get("expect_empty", False))

    try:
        reused = False
        if prebuilt_stl is not None and not expect_empty:
            stl_path = prebuilt_stl
            reused = True
        else:
            stl_path = tmp_dir / f"{_safe_filename(label)}.stl"
            cmd = [
                "openscad",
                "--backend=Manifold",
                "--enable=predictible-output",
                "--export-format=binstl",
            ]
            if not allow_warnings:
                cmd.append("--hardwarnings")
            for d in defines:
                cmd.extend(["-D", d])
            cmd.extend(["-o", str(stl_path), str(scad_path)])

            proc = subprocess.run(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                env=_headless_env(),
            )
            err_txt = proc.stderr or ""

            if expect_empty:
                if rendered_empty(stl_path, err_txt):
                    return {"label": label, "ok": True, "empty": True, "reused": False, "failures": []}
                if stl_path.exists() and stl_path.stat().st_size > 0:
                    return {
                        "label": label,
                        "ok": False,
                        "empty": False,
                        "reused": False,
                        "failures": ["expected empty geometry, but mesh was produced"],
                    }
                errs = [ln.strip() for ln in err_txt.splitlines() if "ERROR" in ln or "WARNING" in ln]
                return {
                    "label": label,
                    "ok": False,
                    "empty": False,
                    "reused": False,
                    "failures": errs or [f"openscad failed (rc={proc.returncode})"],
                }

            if proc.returncode != 0 or not stl_path.exists():
                errs = [ln.strip() for ln in err_txt.splitlines() if "ERROR" in ln or "WARNING" in ln]
                return {
                    "label": label,
                    "ok": False,
                    "empty": False,
                    "reused": False,
                    "failures": errs or [f"openscad failed (rc={proc.returncode})"],
                }

        # A gallery view only has to compile: a warning in it would stop `scad site`.
        if spec.get("render_only"):
            return {"label": label, "ok": True, "empty": False, "view": True, "reused": False, "failures": []}

        bed_mm = spec.get("max_bed") or default_bed
        if bed_mm is not None:
            bed_mm = [float(v) for v in bed_mm]
        overhang_deg = float(spec["overhang_deg"]) if spec.get("overhang_deg") is not None else 45.0
        min_wall_mm = float(spec["min_wall_mm"]) if spec.get("min_wall_mm") is not None else None
        max_unsup = (
            float(spec["max_unsupported_ceiling"])
            if spec.get("max_unsupported_ceiling") is not None
            else None
        )
        max_oh = float(spec["max_overhang_area"]) if spec.get("max_overhang_area") is not None else None

        mesh = geometry_report.load_single_mesh(str(stl_path))
        report = geometry_report.build_report(
            mesh,
            overhang_deg=overhang_deg,
            bed_mm=bed_mm,
            material=material,
            check_thin_walls=min_wall_mm is not None,
            thin_wall_threshold_mm=min_wall_mm if min_wall_mm is not None else 0.8,
        )
        failures = geometry_report.evaluate_checks(
            report,
            strict=True,
            expect_bodies=spec.get("expect_bodies"),
            expect_euler=spec.get("expect_euler"),
            expect_z0=bool(spec.get("expect_z0", False)),
            expect_stable=bool(spec.get("expect_stable", False)),
            max_overhang_area=max_oh,
            max_unsupported_ceiling=max_unsup,
            min_wall_mm=min_wall_mm,
        )
        return {
            "label": label,
            "ok": len(failures) == 0,
            "empty": False,
            "reused": reused,
            "bbox_mm": report["bbox_mm"],
            "z_min": report["bed_contact"]["z_min"],
            "bodies": report["body_count"],
            "failures": failures,
        }
    except Exception as exc:
        return {"label": label, "ok": False, "empty": False, "reused": False, "failures": [str(exc)]}


def run_project_checks(
    projdir,
    *,
    name=None,
    prebuilt_dir=None,
    jobs=None,
    include_sweeps=True,
    allow_warnings=False,
    emit_json=False,
):
    """Run metadata validation and all geometry checks for one project directory."""
    projdir = Path(projdir).resolve()
    name = name or projdir.name
    scad_path = projdir / f"{name}.scad"
    if not scad_path.is_file():
        msg = f"no such project '{name}' (expected {scad_path})"
        if emit_json:
            print(json.dumps({"ok": False, "project": name, "error": msg, "results": []}, indent=2))
        else:
            print(f"error: {msg}", file=sys.stderr)
        return 1

    if not emit_json:
        print(f"=== Checking {name} ===")

    try:
        meta = project_meta.load(projdir)
    except Exception as exc:
        msg = f"{projdir / 'project.toml'}: {exc}"
        if emit_json:
            print(json.dumps({"ok": False, "project": name, "error": msg, "results": []}, indent=2))
        else:
            print(f"error: {msg}", file=sys.stderr)
            print(f"FAIL  {name}: project.toml validation failed", file=sys.stderr)
        return 1

    toml_warnings = []
    if meta["has_toml"]:
        errors, toml_warnings = project_meta.validate(meta["_raw"])
        for w in toml_warnings:
            print(f"warning: {w}", file=sys.stderr)
        for e in errors:
            print(f"error: {e}", file=sys.stderr)
        if errors:
            if emit_json:
                print(
                    json.dumps(
                        {"ok": False, "project": name, "errors": errors, "warnings": toml_warnings, "results": []},
                        indent=2,
                    )
                )
            else:
                print(f"FAIL  {name}: project.toml validation failed", file=sys.stderr)
            return 1
        if not emit_json:
            suffix = f" ({len(toml_warnings)} warning(s))" if toml_warnings else ""
            print(f"{name}: project.toml ok{suffix}")
    elif not emit_json:
        print(f"{name}: no project.toml (fine — defaults apply)")

    prebuilt = Path(prebuilt_dir).resolve() if prebuilt_dir else None
    cases = _build_cases(name, meta, prebuilt, include_sweeps=include_sweeps)
    workers = max(1, min(jobs or default_jobs(), max(1, len(cases))))
    default_bed = meta.get("print", {}).get("max_bed")
    material = meta.get("print", {}).get("material")

    results = [None] * len(cases)
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
            fut_map = {
                ex.submit(_run_case, case, scad_path, tmp_dir, default_bed, material, allow_warnings): idx
                for idx, case in enumerate(cases)
            }
            for fut in concurrent.futures.as_completed(fut_map):
                idx = fut_map[fut]
                results[idx] = fut.result()

    all_ok = all(r["ok"] for r in results)
    if emit_json:
        print(
            json.dumps(
                {
                    "ok": all_ok,
                    "project": name,
                    "warnings": toml_warnings,
                    "results": results,
                },
                indent=2,
            )
        )
    else:
        for r in results:
            if r["ok"]:
                if r.get("empty"):
                    print(f"  PASS  {r['label']} (empty as expected)")
                elif r.get("view"):
                    print(f"  PASS  {r['label']} (view only, compiles)")
                else:
                    b = r["bbox_mm"]
                    tag = " [prebuilt]" if r.get("reused") else ""
                    print(
                        f"  PASS  {r['label']} ({b['x']:.1f}x{b['y']:.1f}x{b['z']:.1f} mm, "
                        f"z_min={r['z_min']:.2f}, bodies={r['bodies']}){tag}"
                    )
            else:
                print(f"  FAIL  {r['label']}: " + "; ".join(r["failures"]))
    return 0 if all_ok else 1


def main(argv=None):
    p = argparse.ArgumentParser(description="Validate and run CADastrophe project geometry checks.")
    p.add_argument("projdir", help="path to projects/<name> directory")
    p.add_argument("--name", default=None, help="override project name (useful for Nix store paths)")
    p.add_argument("--prebuilt-dir", default=None, help="reuse pre-built <name>.stl / <name>-<part>.stl")
    p.add_argument("--jobs", type=int, default=None, help="parallel worker count")
    p.add_argument("--no-sweeps", action="store_true", help="skip [[sweeps]] cases")
    p.add_argument("--allow-warnings", action="store_true", help="omit --hardwarnings from OpenSCAD")
    p.add_argument("--json", action="store_true", help="emit JSON report")
    args = p.parse_args(argv)

    return run_project_checks(
        args.projdir,
        name=args.name,
        prebuilt_dir=args.prebuilt_dir,
        jobs=args.jobs,
        include_sweeps=not args.no_sweeps,
        allow_warnings=args.allow_warnings,
        emit_json=args.json,
    )


if __name__ == "__main__":
    sys.exit(main())
