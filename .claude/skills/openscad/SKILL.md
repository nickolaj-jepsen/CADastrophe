---
name: openscad
description: Author, edit, or debug parametric 3D-printable OpenSCAD parts under projects/ using BOSL2, lib/cadastrophe, and the scad inspect/render/verify loop.
---

# OpenSCAD + BOSL2 Parametric Modeling

Author 3D-printable parts as code and converge on verified geometry without a GUI.
Your feedback channels are numeric geometry/printability reports and rendered PNG/SVG views.
Trust those, not your mental model.

All tooling lives in the dev shell (`nix develop`, or direnv). `BOSL2` and `cadastrophe`
resolve automatically via `OPENSCADPATH`. Run `scad help` for the full CLI.

## The iterate loop (every change)

```
edit .scad  →  scad inspect <p> --heatmap --bed-map  →  fix  →  scad check <p>
```

1. **`scad inspect <p> [--json] [--all | --all6 | --views ...] [--heatmap] [--bed-map]`**
   Builds the STL **once** with `--hardwarnings`, captures `ECHO:`/`WARNING:`/`ERROR:`,
   runs the strict geometry + printability report, and writes diagnostic renders to `output/`.
   When EGL is unavailable in a headless sandbox, `inspect` automatically falls back to
   zero-GL `--heatmap` and `--bed-map` PNGs.
2. **Deep inspection with `scad render <p>`** (reuses the built STL when no `color()` calls exist):
   - `--all` (2×2) / `--all6` (3×2) / `--views iso,bottom,back,left` — parallel montages.
   - `--section x|y|z[=offset]` — 3D cross-section through an exact feature plane (e.g. `--section y=-13`).
   - `--section-2d x|y|z[=offset]` — flat 2D `projection(cut=true)` SVG→PNG (zero GL) to read sub-mm wall thicknesses and chamfers without perspective foreshortening.
   - `--cutaway` — remove the `+x+y+z` octant.
   - `--heatmap [--overhang-deg 45]` — two-panel zero-GL overhang/ceiling map (`green`=bed, `orange`=>45°, `red`=ceiling).
   - `--bed-map` — top-down XY bed-contact footprint (`green`=on bed, `red`=< `z=0`).
   - `--focus x,y,z,dist` / `--camera SPEC` — zoom into pockets, reliefs, or bores.
3. **Verify multi-part projects, collisions, and sweeps:**
   - Per-body: `scad inspect <p> --tag bracket -D 'part="bracket"'`
   - Collision checks (must render empty): `scad verify <p> --expect-empty -D 'part="collide"'`
   - Parameter extremes: `scad sweep <p> --sweep yaw=10,15,25 --expect-z0`
   - Before/after comparison: `scad diff <p> HEAD [--heatmap]`
   - Full manifest gate: `scad check <p>` (runs `project.toml` validation, non-`render_only` `[[parts]]`, `[[checks]]`, `[[sweeps]]`).

## Completion criteria (all required)

- Zero OpenSCAD warnings or assertion failures (`--hardwarnings` passes).
- `is_watertight = true` and `is_winding_consistent = true`.
- Bounding box matches intended real-world mm (and fits `--max-bed`).
- `body_count` and `euler_number` match intended shells and through-holes (`χ = 2 − 2·holes`).
- Print-ready parts grounded at `z_min = 0` (`--expect-z0`) with adequate bed contact on `--bed-map`.
- `--heatmap` shows zero unintended overhangs (>45°) or ceilings.
- Collision checks pass with `--expect-empty` when defined.
- Parametric sweeps pass across the knob range.
- `scad index --write` updated if a project was added/renamed/described (no preview PNGs are committed — the gallery site renders from source via `scad site`).

## Parametric style & shared helpers

- **Units are millimetres.** Top-of-file named parameters, derived math in functions, geometry in modules.
- Set `$fa = 2; $fs = 0.5;` once at the top. Prefer `$fs`/`$fa` over huge `$fn` (reserve local `$fn` for small threads/facets).
- **Model in print orientation:** largest flat face on `z = 0`, Z up, support-free.
- Reuse `lib/cadastrophe/`:
  - `include <cadastrophe/fdm.scad>` — `CADA_LAP`, `CADA_EPS`, `foot_relief()` (45° staircase elephant-foot relief), `teardrop2d()`, `teardrop_hole()`, `bed_bore_countersink()`, `bed_clip()`.
  - `include <cadastrophe/hardware.scad>` — `M3_CLEAR`..`M8_CLEAR`, `M*_HEAD_D/H`, `M*_NUT_W/T`, `M*_WASHER_D`, `PROFILE_8040_*`, `TNUT_40_M8_LEN`, `BED_BAMBU_A1`, `assert_fits_bed()`.

## Manifold safety

- **Overlap unions** by `CADA_EPS`–`CADA_LAP` (0.02–1 mm). Never kiss flush faces.
- **Over-cut subtractions** past every open face by `CADA_EPS`–`CADA_LAP` so no zero-thickness skin survives.
- **Give every shared region volumetric overlap** — edge-only or point-only contact is non-manifold.
- **`assert()` invariants** (wall thicknesses, washer clearances, nut floors, bed fit) so bad tweaks fail loudly.
- **Prefer clean 2D → `linear_extrude` / `rotate_extrude`** over deep stacks of 3D booleans.

## BOSL2 + offline docs lookup

Always include `BOSL2/std.scad`. Threads/fasteners require `BOSL2/screws.scad` or `BOSL2/threading.scad`.

**Look up exact signatures offline against the pinned Nix source:**
```sh
scad docs cuboid                # exact module/function docblock
scad docs teardrop --list       # list matches across BOSL2 and cadastrophe
scad docs foot_relief           # shared repo helper docs
scad docs screw --examples      # include usage examples
```
Never guess BOSL2 parameter names — verify with `scad docs`.

Core patterns:
```openscad
cuboid([40, 30, 20], rounding = 3, edges = "Z", anchor = BOTTOM);
cyl(h = 20, d = 15, chamfer = 2);
cuboid([30, 30, 10]) attach(TOP, BOTTOM) cyl(h = 12, d = 8);
diff()
    cuboid([40, 30, 20], anchor = BOTTOM) {
        attach(TOP) tag("remove") cyl(h = 20 + CADA_LAP, d = M8_CLEAR);
        tag("remove") foot_relief() rect([40, 30]);
    }
```

## Debugging without a GUI

- **`echo()`** prints computed dimensions (surfaced in `scad inspect --json` under `echo`).
- **`assert(cond, "msg")`** turns silent geometry mistakes into hard, located failures.
- **Inspect internals** with `--section x|y|z=offset`, `--section-2d`, or `--cutaway` immediately rather than guessing from an exterior silhouette.

## Project README, metadata & gallery

Keep `projects/<name>/README.md` short (purpose, key parameters, print notes). Put structured metadata (`status`, `printed`, `print`, `bom`, `links`, `[[parts]]`, `[[checks]]`, `[[sweeps]]`) in `projects/<name>/project.toml`. Mark assembled context shots with `render_only = true` so they show on the gallery site, as pictures and in 3D with their `color()`s, without becoming a download or hitting the geometry gate. Set `printed = true` only after a real test print of the committed geometry. Preview with `scad site --serve`.
