---
name: cad-audit
description: Run a structured 4-pass pre-print CAD audit (assembly/tool access, FDM printability, manifold/parametric robustness, and design critique) before printing, releasing, or finalizing a rev-2 rework.
---

# 4-Pass Pre-Print CAD Audit

Audit every project with observed tool output across all four passes. Fix every
defect you find and re-verify with `scad check <project>`, or explicitly document
any intentional trade-off in `projects/<project>/README.md` / `SPEC.md`.

## Pass 1 — Assembly & tool access

Verify the part can actually be built, installed, and serviced with real hardware and tools:
- **Insertion order:** captive nuts, hidden M4/M5 fasteners, and T-nuts can be inserted before covering plates/walls block access.
- **Tool paths:** hex keys, ball-end drivers, sockets, and open-end wrenches have clear straight-in swing paths without hitting adjacent hardware or gussets.
- **Washer & head seats:** flat washers and socket heads clear fillets, chamfers, and edges (`spot_face` or keep-out asserted).
- **Cable & plug clearance:** connector boots, bend radii, and zip-tie relief paths stay clear of rails and brackets.
- **Interference check:** run `scad verify <project> --expect-empty -D 'part="collide"'` (when a `collide` selector exists).

## Pass 2 — FDM printability

Inspect the part in its actual print orientation with zero-GL diagnostics:
- Run `scad inspect <project> --heatmap --bed-map --json` (and per-body `--tag <b> -D 'part="<b>"'` for multi-part plates).
- **Bed adhesion & grounding:** `z_min = 0.00` (`--expect-z0`), generous contact area on `--bed-map`, no geometry poking below `z = 0`.
- **Overhangs & ceilings:** examine every orange (>45°) and red (ceiling) region on `--heatmap`. Verify horizontal bores use `teardrop_hole()` and bed-face rims use the 45° staircase `foot_relief()` (never a straight rebate that creates a 90° overhang).
- **Layer-line load path:** primary bending/pull loads run in-plane with extruded layers rather than pulling layers apart in Z.
- **First-layer squish:** vertical bed-side bores have `bed_bore_countersink()` so elephant foot cannot bind fasteners.
- **Bed fit:** envelope fits `--max-bed` (e.g. `256x256x256` for Bambu A1, allowing room for brims).
- **Cross-sections:** slice through critical pockets, nut floors, and counterbores with `scad render <project> --section-2d <axis>=<offset>`.

## Pass 3 — Manifold & parametric robustness

Verify the source stays clean across knob changes:
- **Warnings as errors:** `scad check <project>` passes with `--hardwarnings` enabled.
- **Boolean hygiene:** unions overlap (`CADA_EPS`/`CADA_LAP`), subtractions over-cut open faces, zero coincident curved/flat skins.
- **Edge-case sweeps:** run `scad sweep <project> --sweep <var>=<min>,<nom>,<max> --expect-z0` on key user-tunable knobs (e.g., `sag=0`, min/max heights, clearances) to expose divide-by-zero or assertion gaps.
- **Assertions:** critical clearances, wall thicknesses, nut floors, and bed size are guarded with `assert(...)`.

## Pass 4 — Design critique

Check engineering economy and repo conventions:
- **Load path & stiffness vs mass:** gussets/ribs carry load directly without redundant bulk; review `est_mass_g` and `scad diff <project> HEAD` deltas against the previous revision.
- **Fastener reuse:** stick to common hardware sizes already in the project/rig bin where practical; reuse constants from `lib/cadastrophe/hardware.scad`.
- **Clean functional surfaces:** confirm no cosmetic text, version markers, or debossed labels appear on printed parts.

## Completion criterion

Report a concise table covering all 4 passes with:
- Exact commands run and observed key numbers (`bbox`, `z_min`, `bed contact`, `overhang/ceiling mm^2`, `bodies`, `euler`, sweep results, `collide` status).
- Every defect found — either fixed (with `scad check <project>` passing afterward) or documented with rationale in `README.md`/`SPEC.md`.
