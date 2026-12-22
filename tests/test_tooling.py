"""Unit and end-to-end tests for CADastrophe's OpenSCAD tooling."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import trimesh

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
REPORT_PY = SCRIPTS_DIR / "geometry_report.py"
DIAG_PY = SCRIPTS_DIR / "mesh_diag.py"
META_PY = SCRIPTS_DIR / "project_meta.py"
DOCS_PY = SCRIPTS_DIR / "bosl2_docs.py"
SITE_ASSETS_PY = SCRIPTS_DIR / "site_assets.py"

sys.path.insert(0, str(SCRIPTS_DIR))
import project_meta  # noqa: E402


def _env_with_lib():
    env = dict(os.environ)
    lib_dir = str(REPO_ROOT / "lib")
    cur = env.get("OPENSCADPATH", "")
    if lib_dir not in cur.split(os.pathsep):
        env["OPENSCADPATH"] = f"{lib_dir}{os.pathsep}{cur}" if cur else lib_dir
    return env


def _box_at(extents, z_min=0.0, x_off=0.0, y_off=0.0):
    m = trimesh.creation.box(extents=extents)
    m.apply_translation([x_off, y_off, extents[2] / 2.0 + z_min])
    return m


def _run_py(script, *args, env=None):
    return subprocess.run(
        [sys.executable, str(script), *args],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
    )


class TestGeometryReport(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def _export(self, mesh, name):
        p = self.tmp / name
        mesh.export(str(p))
        return str(p)

    def test_grounded_cube(self):
        stl = self._export(_box_at([10, 10, 10], z_min=0.0), "grounded.stl")
        res = _run_py(
            REPORT_PY, stl, "--strict", "--json", "--expect-z0", "--expect-bodies", "1", "--max-bed", "256x256x256"
        )
        self.assertEqual(res.returncode, 0, res.stderr + res.stdout)
        data = json.loads(res.stdout)
        self.assertTrue(data["ok"])
        self.assertTrue(data["is_watertight"])
        self.assertTrue(data["bed_contact"]["grounded_at_z0"])
        self.assertFalse(data["bed_contact"]["below_z0"])
        self.assertAlmostEqual(data["bed_contact"]["contact_area_mm2"], 100.0, places=2)
        self.assertAlmostEqual(data["overhangs"]["area_mm2"], 0.0, places=2)
        self.assertTrue(data["bed_fit"]["fits"])

    def test_floating_and_submerged_cubes(self):
        floating = self._export(_box_at([10, 10, 10], z_min=2.0), "floating.stl")
        res_f = _run_py(REPORT_PY, floating, "--strict", "--json", "--expect-z0")
        self.assertEqual(res_f.returncode, 1)
        data_f = json.loads(res_f.stdout)
        self.assertFalse(data_f["ok"])
        self.assertFalse(data_f["bed_contact"]["below_z0"])
        self.assertFalse(data_f["bed_contact"]["grounded_at_z0"])

        submerged = self._export(_box_at([10, 10, 10], z_min=-1.5), "submerged.stl")
        res_s = _run_py(REPORT_PY, submerged, "--strict", "--json", "--expect-z0")
        self.assertEqual(res_s.returncode, 1)
        data_s = json.loads(res_s.stdout)
        self.assertTrue(data_s["bed_contact"]["below_z0"])

    def test_l_overhang_ceiling_detected(self):
        base = _box_at([10, 10, 15], z_min=0.0, x_off=0.0)
        arm = _box_at([10, 10, 5], z_min=10.0, x_off=10.0)
        mesh = trimesh.util.concatenate([base, arm])
        stl = self._export(mesh, "overhang.stl")

        res = _run_py(REPORT_PY, stl, "--json", "--max-overhang-area", "1")
        self.assertEqual(res.returncode, 1)
        data = json.loads(res.stdout)
        self.assertGreater(data["overhangs"]["ceiling_area_mm2"], 90.0)
        z_vals = [lv["z_mm"] for lv in data["overhangs"]["z_levels_mm"]]
        self.assertIn(10.0, z_vals)

    def test_45_degree_slope_not_flagged(self):
        verts = np.array([
            [0, 0, 0], [10, 0, 0], [10, 10, 0], [0, 10, 0],
            [0, 0, 10], [20, 0, 10], [20, 10, 10], [0, 10, 10],
        ], dtype=np.float64)
        faces = np.array([
            [0, 2, 1], [0, 3, 2],
            [4, 5, 6], [4, 6, 7],
            [0, 1, 5], [0, 5, 4],
            [2, 3, 7], [2, 7, 6],
            [3, 0, 4], [3, 4, 7],
            [1, 2, 6], [1, 6, 5],
        ], dtype=np.int64)
        m = trimesh.Trimesh(vertices=verts, faces=faces, process=True)
        stl = self._export(m, "slope45.stl")
        res = _run_py(REPORT_PY, stl, "--strict", "--json", "--overhang-deg", "45")
        self.assertEqual(res.returncode, 0, res.stderr + res.stdout)
        data = json.loads(res.stdout)
        self.assertAlmostEqual(data["overhangs"]["area_mm2"], 0.0, places=3)

    def test_non_watertight_fails_strict_with_valid_json(self):
        m = _box_at([10, 10, 10], z_min=0.0)
        m.update_faces(np.arange(len(m.faces)) != 0)
        stl = self._export(m, "open.stl")
        res = _run_py(REPORT_PY, stl, "--strict", "--json")
        self.assertEqual(res.returncode, 1)
        data = json.loads(res.stdout)
        self.assertFalse(data["ok"])
        self.assertFalse(data["is_watertight"])
        self.assertTrue(data["failures"])

    def test_multi_body_breakdown_and_counts(self):
        m = trimesh.util.concatenate([
            _box_at([10, 10, 10], z_min=0.0, x_off=0.0),
            _box_at([10, 10, 10], z_min=0.0, x_off=25.0),
        ])
        stl = self._export(m, "twobody.stl")
        res1 = _run_py(REPORT_PY, stl, "--strict", "--json", "--expect-bodies", "1")
        self.assertEqual(res1.returncode, 1)
        res2 = _run_py(REPORT_PY, stl, "--strict", "--json", "--expect-bodies", "2")
        self.assertEqual(res2.returncode, 0, res2.stderr + res2.stdout)
        data = json.loads(res2.stdout)
        self.assertEqual(data["body_count"], 2)
        self.assertEqual(len(data["bodies"]), 2)

    def test_rotated_bed_fit(self):
        stl = self._export(_box_at([200, 50, 10], z_min=0.0), "long.stl")
        res_ok = _run_py(REPORT_PY, stl, "--strict", "--json", "--max-bed", "60x210x50")
        self.assertEqual(res_ok.returncode, 0, res_ok.stderr + res_ok.stdout)
        res_bad = _run_py(REPORT_PY, stl, "--strict", "--json", "--max-bed", "150x150x50")
        self.assertEqual(res_bad.returncode, 1)


class TestMeshDiag(unittest.TestCase):
    def test_bed_map_and_heatmap_pngs(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            m = trimesh.util.concatenate([
                _box_at([10, 10, 15], z_min=0.0, x_off=0.0),
                _box_at([10, 10, 5], z_min=10.0, x_off=10.0),
            ])
            stl = tmp / "part.stl"
            m.export(str(stl))
            bed_png = tmp / "bed.png"
            hm_png = tmp / "hm.png"

            r1 = _run_py(DIAG_PY, str(stl), "--bed-map", str(bed_png), "--size", "240x240")
            self.assertEqual(r1.returncode, 0, r1.stderr)
            self.assertTrue(bed_png.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))

            r2 = _run_py(DIAG_PY, str(stl), "--heatmap", str(hm_png), "--size", "240x240")
            self.assertEqual(r2.returncode, 0, r2.stderr)
            self.assertTrue(hm_png.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))


class TestProjectMeta(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_missing_file_returns_defaults(self):
        p = self.tmp / "empty-proj"
        p.mkdir()
        meta = project_meta.load(p)
        self.assertEqual(meta["name"], "empty-proj")
        self.assertFalse(meta["has_toml"])
        self.assertFalse(meta["printed"])
        self.assertEqual(meta["parts"], [])
        self.assertEqual(meta["checks"], [])
        self.assertEqual(meta["sweeps"], [])

    def test_valid_manifest_modes_and_unknown_key_warning(self):
        p = self.tmp / "ok-proj"
        p.mkdir()
        (p / "project.toml").write_text(
            '[project]\n'
            'title = "Test"\n'
            'status = "wip"\n'
            'printed = true\n'
            'unknown_k = 1\n'
            '[[parts]]\n'
            'name = "body-a"\n'
            'defines = ["part=\\"a\\""]\n'
            'expect_bodies = 1\n'
            'expect_z0 = true\n'
            '[[parts]]\n'
            'name = "asm"\n'
            'defines = ["part=\\"asm\\""]\n'
            'render_only = true\n'
            '[[checks]]\n'
            'name = "collide"\n'
            'defines = ["part=\\"collide\\""]\n'
            'expect_empty = true\n'
            '[[sweeps]]\n'
            'name = "w"\n'
            'var = "w"\n'
            'values = [10, 20]\n',
            encoding="utf-8",
        )
        res = _run_py(META_PY, str(p), "--check")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("unknown key", res.stderr)

        parts_res = _run_py(META_PY, str(p), "--parts")
        self.assertEqual(parts_res.returncode, 0, parts_res.stderr)
        lines = parts_res.stdout.strip().splitlines()
        self.assertEqual(lines[0], 'body-a\tbuild\tpart="a"')
        self.assertEqual(lines[1], 'asm\trender\tpart="asm"')

        checks = json.loads(_run_py(META_PY, str(p), "--checks").stdout)
        self.assertTrue(checks[0]["expect_empty"])
        sweeps = json.loads(_run_py(META_PY, str(p), "--sweeps").stdout)
        self.assertEqual(sweeps[0]["values"], [10, 20])

        loaded = project_meta.load(p)
        self.assertTrue(loaded["printed"])
        self.assertTrue(loaded["parts"][1]["render_only"])
        self.assertEqual(loaded["parts"][0]["expect_bodies"], 1)

    def test_invalid_types_rejected(self):
        p = self.tmp / "bad-proj"
        p.mkdir()
        (p / "project.toml").write_text(
            '[print]\nwalls = true\n[[parts]]\nname = "Bad_Name"\n',
            encoding="utf-8",
        )
        res = _run_py(META_PY, str(p), "--check")
        self.assertEqual(res.returncode, 1)
        self.assertIn("wrong type", res.stderr)
        self.assertIn("Bad_Name", res.stderr)


class TestBosl2Docs(unittest.TestCase):
    def test_exact_and_substring_lookups(self):
        env = _env_with_lib()
        r1 = _run_py(DOCS_PY, "cuboid", env=env)
        self.assertEqual(r1.returncode, 0, r1.stderr)
        self.assertIn("BOSL2/shapes3d.scad", r1.stdout)

        r2 = _run_py(DOCS_PY, "foot_relief", env=env)
        self.assertEqual(r2.returncode, 0, r2.stderr)
        self.assertIn("cadastrophe/fdm.scad", r2.stdout)

        r3 = _run_py(DOCS_PY, "teardrop", "--list", env=env)
        self.assertEqual(r3.returncode, 0, r3.stderr)
        self.assertIn("BOSL2/shapes3d.scad", r3.stdout)
        self.assertIn("cadastrophe/fdm.scad", r3.stdout)


class TestScadCliEndToEnd(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.ws = Path(self._tmp.name)
        shutil.copy2(REPO_ROOT / "flake.nix", self.ws / "flake.nix")
        shutil.copy2(REPO_ROOT / "README.md", self.ws / "README.md")
        shutil.copytree(REPO_ROOT / "lib", self.ws / "lib")
        shutil.copytree(REPO_ROOT / "scripts", self.ws / "scripts")
        (self.ws / "projects").mkdir()
        for name in ("ebrake-bracket", "uniflag"):
            shutil.copytree(REPO_ROOT / "projects" / name, self.ws / "projects" / name)
        self.env = _env_with_lib()

    def tearDown(self):
        self._tmp.cleanup()

    def _scad(self, *args):
        return subprocess.run(
            ["bash", str(self.ws / "scripts" / "scad.sh"), *args],
            cwd=str(self.ws),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=self.env,
        )

    def test_repo_projects_cli(self):
        self.assertEqual(self._scad("validate", "--all").returncode, 0)
        # The workspace holds a subset of the projects, so index that subset; the
        # flake's own index check covers the repo README.
        self.assertEqual(self._scad("index", "--write").returncode, 0)
        self.assertEqual(self._scad("index", "--check").returncode, 0)
        r_chk = self._scad("check", "--all")
        self.assertEqual(r_chk.returncode, 0, r_chk.stderr + r_chk.stdout)

        r_docs = self._scad("docs", "cuboid")
        self.assertEqual(r_docs.returncode, 0, r_docs.stderr)
        self.assertIn("BOSL2/shapes3d.scad", r_docs.stdout)

        r_ver = self._scad("verify", "ebrake-bracket", "--json", "--expect-z0")
        self.assertEqual(r_ver.returncode, 0, r_ver.stderr + r_ver.stdout)
        self.assertTrue(json.loads(r_ver.stdout)["ok"])

        r_ins = self._scad("inspect", "ebrake-bracket", "--json", "--no-render", "--heatmap", "--bed-map")
        self.assertEqual(r_ins.returncode, 0, r_ins.stderr + r_ins.stdout)
        ins_data = json.loads(r_ins.stdout)
        self.assertTrue(ins_data["ok"])
        self.assertEqual(len(ins_data["outputs"]), 2)

        r_s2d = self._scad("render", "ebrake-bracket", "--section-2d", "x=20")
        self.assertEqual(r_s2d.returncode, 0, r_s2d.stderr)
        self.assertTrue((self.ws / "projects/ebrake-bracket/output/ebrake-bracket_section2d_x.png").is_file())
        self.assertTrue((self.ws / "projects/ebrake-bracket/output/ebrake-bracket_section2d_x.svg").is_file())

    def test_multipart_fixture_lib_empty_sweep_and_diff(self):
        fix = self.ws / "projects" / "fixture"
        fix.mkdir()
        (fix / "fixture.scad").write_text(
            'include <BOSL2/std.scad>\n'
            'include <cadastrophe/fdm.scad>\n'
            'include <cadastrophe/hardware.scad>\n'
            '$fa = 2; $fs = 0.5;\n'
            'part = "plate";\n'
            'w = 20;\n'
            'clash = false;\n'
            'assert_fits_bed([w, 20, 10]);\n'
            'module body_a() {\n'
            '    bed_clip() diff() {\n'
            '        cuboid([w, 20, 10], anchor = BOTTOM);\n'
            '        tag("remove") foot_relief() rect([w, 20]);\n'
            '        tag("remove") translate([0, 0, 5]) rotate([0, 90, 0]) teardrop_hole(M4_CLEAR, w + 4, center = true);\n'
            '    }\n'
            '}\n'
            'module body_b() {\n'
            '    translate([clash ? 0 : 40, 0, 0]) cuboid([10, 10, 10], anchor = BOTTOM);\n'
            '}\n'
            'if (part == "a") body_a();\n'
            'else if (part == "b") body_b();\n'
            'else if (part == "asm") { body_a(); color("red") body_b(); }\n'
            'else if (part == "collide") intersection() { body_a(); body_b(); }\n'
            'else { body_a(); body_b(); }\n',
            encoding="utf-8",
        )
        (fix / "project.toml").write_text(
            '[project]\n'
            'title = "Fixture"\n'
            'description = "Multi-part test fixture."\n'
            '[[parts]]\n'
            'name = "a"\n'
            'defines = ["part=\\"a\\""]\n'
            'expect_bodies = 1\n'
            'expect_z0 = true\n'
            '[[parts]]\n'
            'name = "b"\n'
            'defines = ["part=\\"b\\""]\n'
            'expect_bodies = 1\n'
            'expect_z0 = true\n'
            '[[parts]]\n'
            'name = "asm"\n'
            'defines = ["part=\\"asm\\""]\n'
            'render_only = true\n'
            '[[checks]]\n'
            'name = "collide"\n'
            'defines = ["part=\\"collide\\""]\n'
            'expect_empty = true\n',
            encoding="utf-8",
        )

        # Multi-part build exports hyphenated names and skips render_only parts.
        r_bld = self._scad("build", "fixture")
        self.assertEqual(r_bld.returncode, 0, r_bld.stderr + r_bld.stdout)
        out = fix / "output"
        for f in ("fixture.stl", "fixture.3mf", "fixture-a.stl", "fixture-a.3mf", "fixture-b.stl", "fixture-b.3mf"):
            self.assertTrue((out / f).is_file(), f"missing {f}")
        self.assertFalse((out / "fixture-asm.stl").exists())

        r_ok = self._scad("verify", "fixture", "--expect-empty", "-D", 'part="collide"')
        self.assertEqual(r_ok.returncode, 0, r_ok.stderr + r_ok.stdout)
        r_bad = self._scad("verify", "fixture", "--expect-empty", "-D", 'part="collide"', "-D", "clash=true")
        self.assertEqual(r_bad.returncode, 1)

        r_sw = self._scad("sweep", "fixture", "--sweep", "w=20,30,40", "-D", 'part="a"', "--expect-z0", "--expect-bodies", "1")
        self.assertEqual(r_sw.returncode, 0, r_sw.stderr + r_sw.stdout)

        r_chk = self._scad("check", "fixture")
        self.assertEqual(r_chk.returncode, 0, r_chk.stderr + r_chk.stdout)

        subprocess.run(["git", "init"], cwd=str(self.ws), check=True, stdout=subprocess.DEVNULL)
        subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=str(self.ws), check=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=str(self.ws), check=True)
        subprocess.run(["git", "add", "projects/fixture"], cwd=str(self.ws), check=True)
        subprocess.run(["git", "commit", "-m", "init"], cwd=str(self.ws), check=True, stdout=subprocess.DEVNULL)

        scad_txt = (fix / "fixture.scad").read_text(encoding="utf-8")
        (fix / "fixture.scad").write_text(scad_txt.replace("w = 20;", "w = 28;"), encoding="utf-8")
        r_diff = self._scad("diff", "fixture", "HEAD", "--heatmap", "-D", 'part="a"')
        self.assertEqual(r_diff.returncode, 0, r_diff.stderr + r_diff.stdout)
        self.assertIn("delta", r_diff.stdout)
        self.assertTrue((out / "fixture_diff.png").is_file())


class TestSiteAssets(unittest.TestCase):
    def _make_png(self, path):
        path.write_bytes(
            b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
            b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\x0f\x00"
            b"\x00\x01\x01\x00\x05\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82"
        )

    def _make_project(self, root, name, *, status="wip", printed=False, multipart=False, with_outputs=True):
        proj = root / "projects" / name
        out = proj / "output"
        out.mkdir(parents=True)
        (proj / f"{name}.scad").write_text(
            "// --- dims ---\n"
            "size = 20; // overall width\n"
            "module main() { cube(size); }\n"
            "main();\n",
            encoding="utf-8",
        )
        (proj / "README.md").write_text(f"# {name}\n\nNotes for {name}.\n", encoding="utf-8")
        parts_toml = ""
        if multipart:
            parts_toml = (
                '[[parts]]\nname = "cap"\ndefines = [\'part="cap"\']\n'
                '[[parts]]\nname = "assembly"\ndefines = [\'part="assembly"\']\nrender_only = true\n'
            )
        (proj / "project.toml").write_text(
            f'[project]\ntitle = "{name.title()}"\ndescription = "Test {name}."\n'
            f'status = "{status}"\nprinted = {"true" if printed else "false"}\n'
            f'tags = ["test"]\n[print]\nmaterial = "PETG"\nsupports = false\n{parts_toml}',
            encoding="utf-8",
        )
        mesh = _box_at([20, 20, 10], z_min=0.0)
        if with_outputs:
            mesh.export(str(out / f"{name}.stl"))
            (out / f"{name}.3mf").write_bytes(b"3mf-placeholder")
            for view in ("iso", "front", "top", "right"):
                self._make_png(out / f"{name}_{view}.png")
            if multipart:
                mesh.export(str(out / f"{name}-cap.stl"))
                (out / f"{name}-cap.3mf").write_bytes(b"3mf-cap")
                for view in ("iso", "front", "top", "right"):
                    self._make_png(out / f"{name}-cap_{view}.png")
                    self._make_png(out / f"{name}-assembly_{view}.png")
        return mesh

    def test_manifest_generation_and_artifacts_reuse(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            mesh = self._make_project(tmp, "alpha-part", status="released", printed=True, multipart=False, with_outputs=False)
            self._make_project(tmp, "beta-kit", status="wip", printed=False, multipart=True, with_outputs=True)

            # Pre-built artifacts directory simulates Nix `result/`.
            artifacts = tmp / "artifacts"
            artifacts.mkdir()
            mesh.export(str(artifacts / "alpha-part.stl"))
            (artifacts / "alpha-part.3mf").write_bytes(b"prebuilt-3mf")
            for view in ("iso", "front", "top", "right"):
                self._make_png(tmp / "projects/alpha-part/output" / f"alpha-part_{view}.png")

            manifest_path = tmp / "site/.generated/manifest.json"
            res = _run_py(
                SITE_ASSETS_PY,
                "--root", str(tmp),
                "--manifest", str(manifest_path),
                "--artifacts", str(artifacts),
                "--skip-render",
            )
            self.assertEqual(res.returncode, 0, res.stderr + res.stdout)
            self.assertTrue((tmp / "projects/alpha-part/output/alpha-part.stl").is_file())
            self.assertEqual((tmp / "projects/alpha-part/output/alpha-part.3mf").read_bytes(), b"prebuilt-3mf")

            data = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertEqual(data["siteTitle"], "CADastrophe")
            self.assertIsNone(data["repo"])
            names = [p["name"] for p in data["projects"]]
            self.assertEqual(names, ["alpha-part", "beta-kit"])

            alpha, beta = data["projects"]
            self.assertTrue(alpha["printed"])
            self.assertEqual(alpha["primary"]["downloads"]["primary"]["url"], "models/alpha-part.3mf")
            self.assertEqual(alpha["primary"]["downloads"]["primary"]["size"], "12 B")
            self.assertEqual(alpha["params"][0]["name"], "size")
            self.assertEqual(beta["stages"][0]["kind"], "assembly")
            self.assertEqual(beta["stages"][1]["kind"], "plate")
            self.assertEqual(beta["stages"][2]["kind"], "part")
            self.assertIn("parts", [t["id"] for t in beta["toc"]])
            self.assertIn("source", [t["id"] for t in beta["toc"]])

            # With --repo, download URLs target the rolling GitHub release.
            manifest_repo = tmp / "site/.generated/manifest-repo.json"
            res_r = _run_py(
                SITE_ASSETS_PY,
                "--root", str(tmp),
                "--manifest", str(manifest_repo),
                "--skip-render",
                "--repo", "owner/CADastrophe",
            )
            self.assertEqual(res_r.returncode, 0, res_r.stderr + res_r.stdout)
            data_r = json.loads(manifest_repo.read_text(encoding="utf-8"))
            self.assertEqual(
                data_r["projects"][0]["primary"]["downloads"]["primary"]["url"],
                "https://github.com/owner/CADastrophe/releases/download/latest/alpha-part.3mf",
            )


if __name__ == "__main__":
    unittest.main()
