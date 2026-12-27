"""Slice a part with Bambu Studio's own profiles and check where it lands on the bed.

`scad slice` builds the STL and calls run() here. The printer's presets, places to keep
clear and named settings come from printers/<printer>.toml, the part's walls, infill, brim
and position from project.toml. The checks read the G-code, so they see the brim as it
really prints and any move or turn Studio made on its own.
"""
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
import tomllib
from pathlib import Path

import numpy as np
import trimesh

BRIM_TYPES = {"none": "no_brim", "outer": "outer_only", "inner": "inner_only", "both": "outer_and_inner"}
SIDES = {"left": (0, -1), "right": (0, 1), "front": (1, -1), "back": (1, 1)}
META_KEYS = {"name", "type", "from", "inherits", "include", "instantiation", "setting_id"}
WORD = re.compile(r"([XYIJE])(-?\d*\.?\d+)")


class SliceError(Exception):
    """Something the user has to fix before the part can be sliced."""


class DoesNotFit(SliceError):
    """The part itself is larger than the bed, or placed over its edge."""


# --- printer and part settings ---------------------------------------------------------

def load_printer(root, name=None):
    files = {f.stem: f for f in sorted((Path(root) / "printers").glob("*.toml"))}
    if name is None and len(files) == 1:
        name = next(iter(files))
    if name not in files:
        raise SliceError(f"choose a printer with --printer: {', '.join(files) or 'none in printers/'}")
    return {"id": name, **tomllib.loads(files[name].read_text(encoding="utf-8"))}


def profile_dir(studio):
    """Studio updates its profiles in the user's settings, so those win over the shipped ones."""
    config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    shipped = Path(studio).resolve().parent.parent / "share"
    for d in (config / "BambuStudio/system/BBL", shipped / "BambuStudio/profiles/BBL"):
        if (d / "machine").is_dir():
            return d
    raise SliceError("Bambu Studio's profiles were not found; start Studio once to set them up")


def load_profile(profiles, kind, name):
    """A preset with everything it inherits filled in; the command line does not do that itself."""
    path = next((Path(profiles) / kind).rglob(f"{name}.json"), None)
    if path is None:
        raise SliceError(f"Bambu Studio has no {kind} preset '{name}'")
    own = json.loads(path.read_text(encoding="utf-8"))
    out = load_profile(profiles, kind, own["inherits"]) if own.get("inherits") else {}
    for template in own.get("include", []):
        out.update({k: v for k, v in load_profile(profiles, kind, template).items() if k not in META_KEYS})
    out.update({k: v for k, v in own.items() if k not in ("inherits", "include")})
    return out


def wanted_settings(print_cfg, printer, material):
    """The part's settings under Studio's names: named sets first, project.toml's own keys on top."""
    out = {}
    for name in print_cfg.get("settings", []):
        if name not in printer.get("settings", {}):
            raise SliceError(f"printers/{printer['id']}.toml has no [settings.{name}]")
        chosen = printer["settings"][name]
        out.update({k: v for k, v in chosen.items() if not isinstance(v, dict)})
        out.update(chosen.get(material, {}))
    for ours, theirs in (("layer_height_mm", "layer_height"), ("walls", "wall_loops"),
                         ("infill_pattern", "sparse_infill_pattern"), ("brim_mm", "brim_width")):
        if ours in print_cfg:
            out[theirs] = print_cfg[ours]
    if "supports" in print_cfg:
        out["enable_support"] = int(print_cfg["supports"])
    if "brim" in print_cfg:
        out["brim_type"] = BRIM_TYPES[print_cfg["brim"]]
    infill = print_cfg.get("infill")
    if isinstance(infill, str):
        found = re.search(r"\d+(?:\.\d+)?", infill)
        if not found:
            raise SliceError(f"infill '{infill}' has no number")
        infill = float(found.group())
    elif infill is not None and 0 < infill <= 1:
        infill *= 100
    if infill is not None:
        out["sparse_infill_density"] = f"{infill:g}%"
    return out


def pick_material(material, printer):
    """The first material the printer has a preset for in text such as 'PETG or ASA'."""
    known = printer["filaments"]
    if not material:
        raise SliceError(f"set material under [print] in project.toml, or use --material: {', '.join(known)}")
    for word in re.findall(r"[A-Za-z0-9+-]+", material):
        if word.upper() in known:
            return word.upper()
    raise SliceError(f"no filament preset for '{material}'; printers/{printer['id']}.toml knows {', '.join(known)}")


def apply_settings(wanted, process, filament):
    """Write the settings into the two presets and return what changed as {key: (stock, used)}."""
    changed = {}
    for preset in (process, filament):
        mine = []
        for key in sorted(wanted.keys() & preset.keys()):
            stock = preset[key]
            used = [str(wanted[key])] * len(stock) if isinstance(stock, list) else str(wanted[key])
            if used != stock:
                preset[key] = used
                mine.append(key)
                changed[key] = tuple(v[0] if isinstance(v, list) else v for v in (stock, used))
        # Studio throws away every value that is not on this list when it opens the project.
        preset["different_settings_to_system"] = [";".join(mine)]
    unknown = wanted.keys() - process.keys() - filament.keys()
    if unknown:
        raise SliceError(f"Bambu Studio's presets have no setting {', '.join(sorted(unknown))}")
    return changed


def check_used(wanted, gcode):
    """Studio swaps a value it does not know for another one without a word."""
    for key, value in wanted.items():
        used = (_comment(gcode, key) or "nothing").split(",")[0]
        try:
            same = float(used.rstrip("%")) == float(str(value).rstrip("%"))
        except ValueError:
            same = used == str(value)
        if not same:
            raise SliceError(f"Bambu Studio used {used} for {key}, not '{value}'")


# --- first layer -----------------------------------------------------------------------

def _arc(p, q, centre, clockwise):
    a0, a1 = (math.atan2(v[1] - centre[1], v[0] - centre[0]) for v in (p, q))
    sweep = (a0 - a1 if clockwise else a1 - a0) % (2 * math.pi) or 2 * math.pi
    n = max(2, math.ceil(sweep / math.radians(5)))
    r, sign = math.dist(p, centre), -1 if clockwise else 1
    return [(centre[0] + r * math.cos(a0 + sign * sweep * i / n), centre[1] + r * math.sin(a0 + sign * sweep * i / n))
            for i in range(1, n)] + [q]


def first_layer(gcode):
    """The first layer's lines as (n, 5) arrays x0 y0 x1 y1 width, brim and part apart."""
    lines = {"brim": [], "part": []}
    pos, width, kind, layers = (0.0, 0.0), 0.0, None, 0
    for line in gcode.splitlines():
        if line.startswith("; CHANGE_LAYER"):
            layers += 1
            if layers > 1:
                break
        elif line.startswith("; FEATURE: "):
            feature = line[11:].strip()
            kind = {"Brim": "brim", "Custom": None}.get(feature, "part")
        elif line.startswith("; LINE_WIDTH: "):
            width = float(line[14:])
        elif line[:3] in ("G0 ", "G1 ", "G2 ", "G3 "):
            words = {k: float(v) for k, v in WORD.findall(line.split(";")[0])}
            end = (words.get("X", pos[0]), words.get("Y", pos[1]))
            if layers and kind and words.get("E", 0) > 0:
                path = [end]
                if line[1] in "23":
                    centre = (pos[0] + words.get("I", 0), pos[1] + words.get("J", 0))
                    path = _arc(pos, end, centre, line[1] == "2")
                lines[kind] += [(*a, *b, width) for a, b in zip([pos, *path], path) if a != b]
            pos = end
    return {k: np.array(v, dtype=float).reshape(-1, 5) for k, v in lines.items()}


def extent(lines):
    """Outer edge of the lines, their width included: x0 y0 x1 y1."""
    half = lines[:, 4] / 2
    lo = [np.minimum(lines[:, i], lines[:, i + 2]) - half for i in (0, 1)]
    hi = [np.maximum(lines[:, i], lines[:, i + 2]) + half for i in (0, 1)]
    return [float(v.min()) for v in lo] + [float(v.max()) for v in hi]


def crosses(lines, area):
    """Does any line, its width included, reach into the rectangle x0 y0 x1 y1?"""
    half = lines[:, 4] / 2
    enter, leave = np.zeros(len(lines)), np.ones(len(lines))
    for i in (0, 1):
        start, step = lines[:, i], lines[:, i + 2] - lines[:, i]
        lo, hi = area[i] - half, area[i + 2] + half
        with np.errstate(divide="ignore", invalid="ignore"):
            t = np.sort([(lo - start) / step, (hi - start) / step], axis=0)
        still = step == 0
        inside = (start > lo) & (start < hi)
        t[0][still], t[1][still] = np.where(inside[still], 0, 2), np.where(inside[still], 1, -1)
        enter, leave = np.maximum(enter, t[0]), np.minimum(leave, t[1])
    return bool((enter < leave).any())


def brim_lines(layer):
    """Brim lines outside the part on each side, counted straight out from its outermost edge."""
    out = {}
    for side, (axis, sign) in SIDES.items():
        part, brim, other = layer["part"], layer["brim"], 1 - axis
        far = np.minimum(sign * part[:, axis], sign * part[:, axis + 2])
        edge = part[far > far.max() - 0.05]
        longest = edge[np.argmax(np.abs(edge[:, other + 2] - edge[:, other]))]
        at = (longest[other] + longest[other + 2]) / 2 + 1e-4  # never exactly on a corner of the brim
        a, b = brim[:, other] - at, brim[:, other + 2] - at
        cut = brim[a * b < 0]
        t = (at - cut[:, other]) / (cut[:, other + 2] - cut[:, other])
        hit = cut[:, axis] + t * (cut[:, axis + 2] - cut[:, axis])
        out[side] = int((sign * hit > far.max()).sum())
    return out


def check_layer(layer, outline, bed, keep_out):
    """(problems, warnings) about where the part lies. `outline` is its own x0 y0 x1 y1."""
    lines = np.concatenate([layer["part"], layer["brim"]])
    x0, y0, x1, y1 = extent(lines)
    problems, warnings = [], []
    if x0 < 0 or y0 < 0 or x1 > bed[0] or y1 > bed[1]:
        problems.append("the first layer does not fit on the bed; Studio cuts the brim off at the edge")
    box = [min(x0, outline[0]), min(y0, outline[1]), max(x1, outline[2]), max(y1, outline[3])]
    for zone in keep_out:
        a = zone["area"]
        # Some zones count the whole bounding box, its empty parts included.
        if zone.get("bounding_box"):
            inside = box[0] < a[2] and a[0] < box[2] and box[1] < a[3] and a[1] < box[3]
        else:
            inside = crosses(lines, a)
        if inside:
            found = warnings if zone.get("warn_only") else problems
            found.append(f"in the {zone['name']} (X {a[0]}-{a[2]}, Y {a[1]}-{a[3]}): {zone['why']}")
    return problems, warnings


# --- slicing ---------------------------------------------------------------------------

def place(stl, out, centre):
    mesh = trimesh.load(stl)
    lo, hi = mesh.bounds
    mesh.apply_translation([centre[0] - (lo[0] + hi[0]) / 2, centre[1] - (lo[1] + hi[1]) / 2, -lo[2]])
    mesh.export(out)
    return mesh.bounds


def _comment(gcode, name):
    found = re.search(rf"^; (?:.*; )?{re.escape(name)} ?[=:] ?(.+)$", gcode, re.MULTILINE)
    return found.group(1).strip() if found else None


def run(stl, label, print_cfg, printer, project_out):
    """Slice one STL; returns the report and leaves the Studio project in project_out if it passed."""
    project_out = Path(project_out)
    project_out.unlink(missing_ok=True)  # an old one must not pass for this one
    studio = shutil.which("bambu-studio")
    if studio is None:
        raise SliceError("Bambu Studio is not on PATH")
    profiles = profile_dir(studio)
    machine = load_profile(profiles, "machine", printer["machine"])
    # The brim type is the one setting we use whose default is in Studio's code, not its presets.
    process = {"brim_type": "auto_brim", **load_profile(profiles, "process", printer["process"])}
    material = pick_material(print_cfg.get("material"), printer)
    filament = load_profile(profiles, "filament", printer["filaments"][material])
    wanted = wanted_settings(print_cfg, printer, material)
    changed = apply_settings(wanted, process, filament)
    bed = np.array([[float(v) for v in p.split("x")] for p in machine["printable_area"]]).max(0)

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        placed = tmp / f"{label}.stl"
        lo, hi = place(stl, placed, print_cfg.get("center", bed / 2))
        if (lo[:2] < 0).any() or (hi[:2] > bed).any():
            size = " x ".join(f"{v:.0f}" for v in (hi - lo)[:2])
            raise DoesNotFit(f"{label} is {size} mm and does not fit on the {bed[0]:.0f} x {bed[1]:.0f} mm bed there")
        for name, preset in (("machine", machine), ("process", process), ("filament", filament)):
            (tmp / f"{name}.json").write_text(json.dumps({**preset, "from": "system"}), encoding="utf-8")
        # Without --arrange 0 Studio moves and turns the part. A home of its own keeps the
        # user's Studio settings out of it. It writes result.json where it is started.
        proc = subprocess.run(
            [studio, "--load-settings", "machine.json;process.json", "--load-filaments", "filament.json",
             "--curr-bed-type", printer["plate"], "--arrange", "0", "--orient", "0", "--slice", "0",
             "--debug", "1", "--outputdir", str(tmp), "--export-3mf", "project.3mf", placed.name],
            cwd=tmp, env={**os.environ, "HOME": str(tmp), "XDG_CONFIG_HOME": str(tmp / "config")},
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        )
        gcode_file = tmp / "plate_1.gcode"
        if proc.returncode != 0 or not gcode_file.is_file():
            raise SliceError(f"Bambu Studio could not slice {label}:\n{proc.stdout.strip()[-800:]}")
        gcode = gcode_file.read_text(encoding="utf-8", errors="replace")
        check_used(wanted, gcode)
        layer = first_layer(gcode)
        problems, notes = check_layer(layer, [*lo[:2], *hi[:2]], bed, printer.get("keep_out", []))
        if not problems:
            project_out.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(tmp / "project.3mf", project_out)

    brim = print_cfg.get("brim")
    lines = brim_lines(layer) if len(layer["brim"]) else dict.fromkeys(SIDES, 0)
    if brim is None:
        notes.append("no brim set in project.toml, so Studio chose: "
                     + ("it added one" if any(lines.values()) else "no brim"))
    elif brim in ("outer", "both") and not all(lines.values()):
        notes.append("no brim on the " + ", ".join(s for s, n in lines.items() if not n) + " side")
    version = re.search(r"BambuStudio (\S+)", gcode)
    dated = re.search(r"date: *(\d{8})", machine["machine_start_gcode"])
    for what, now, then in (("Bambu Studio", version, printer.get("studio")),
                            ("the start G-code", dated, printer.get("start_gcode"))):
        if now and then and now.group(1) != then:
            notes.append(f"{what} is {now.group(1)}, printers/{printer['id']}.toml was checked with {then}")
    bed_temp = re.search(r"^M190 S(\d+)", gcode, re.MULTILINE)
    return {
        "part": label,
        "printer": printer["id"],
        "ok": not problems,
        "problems": problems,
        "notes": notes,
        "time": _comment(gcode, "total estimated time"),
        "filament_g": float(_comment(gcode, "total filament weight [g]")),
        "filament": filament["name"],
        "plate": _comment(gcode, "curr_bed_type"),
        "first_layer_bed_c": int(bed_temp.group(1)) if bed_temp else None,
        "first_layer_xy": [round(v, 1) for v in extent(np.concatenate([layer["part"], layer["brim"]]))],
        "brim": brim or "auto",
        "brim_lines": lines,
        "changed": {k: {"stock": a, "used": b} for k, (a, b) in changed.items()},
        "project": str(project_out) if not problems else None,
    }


def summary(report):
    x0, y0, x1, y1 = report["first_layer_xy"]
    out = [f"{report['part']} on {report['printer']}: {'ok' if report['ok'] else 'FAIL'}"]
    out += [f"  FAIL      {p}" for p in report["problems"]]
    out += [f"  note      {n}" for n in report["notes"]]
    brim = ", ".join(f"{side} {n}" for side, n in report["brim_lines"].items())
    out += [
        f"  time      {report['time']}, {report['filament_g']:.0f} g",
        f"  filament  {report['filament']}",
        f"  plate     {report['plate']}, {report['first_layer_bed_c']} °C on the first layer",
        f"  layer 1   X {x0}-{x1}, Y {y0}-{y1}",
        f"  brim      {report['brim']}; lines outside: {brim}",
        *(f"  changed   {k} {v['used']} (stock {v['stock']})" for k, v in report["changed"].items()),
    ]
    if report["project"]:
        out.append(f"  project   {report['project']}")
    return "\n".join(out)
