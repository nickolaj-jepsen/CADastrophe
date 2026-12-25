"""Unit tests for scripts/site_assets.py."""
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import site_assets  # noqa: E402


class TestSiteAssets(unittest.TestCase):
    def test_material_density_primary_and_fallback(self):
        self.assertEqual(site_assets._material_density("PETG or ASA"), (1.27, "PETG"))
        self.assertEqual(site_assets._material_density("PLA (PETG if it hangs somewhere hot)"), (1.24, "PLA"))
        self.assertEqual(site_assets._material_density("ASA"), (1.07, "ASA"))
        self.assertEqual(site_assets._material_density("TPU 95A"), (1.21, "TPU"))
        self.assertEqual(site_assets._material_density(None), (1.27, "PETG"))
        self.assertEqual(site_assets._material_density("unknown blend"), (1.27, "PETG"))

    def test_collect_artifact_ctx_prefers_3mf_and_webp_with_fallbacks(self):
        with tempfile.TemporaryDirectory() as tmp:
            outdir = Path(tmp)
            (outdir / "part.stl").write_bytes(b"stl")
            (outdir / "part.3mf").write_bytes(b"3mf")
            (outdir / "part_iso.webp").write_bytes(b"webp")
            (outdir / "part_iso_thumb.webp").write_bytes(b"thumb")
            (outdir / "part_front.png").write_bytes(b"png")

            with mock.patch.object(
                site_assets,
                "mesh_stats",
                return_value={
                    "bbox": "10.0 × 20.0 × 30.0 mm",
                    "volume": "5.0 cm³",
                    "triangles": "12",
                    "bodies": 1,
                    "watertight": True,
                    "estMass": "~6.2 g",
                    "estMassMaterial": "PLA",
                },
            ):
                art = site_assets._collect_artifact_ctx(
                    "part", "Part", outdir, "owner/repo", material="PLA", max_bed=[256, 256, 256]
                )

            self.assertEqual(art["model"], "models/part.3mf")
            self.assertEqual(art["modelFile"], "part.3mf")
            self.assertEqual(art["stl"], "models/part.stl")
            self.assertEqual(art["maxBed"], [256.0, 256.0, 256.0])
            self.assertEqual(art["images"][0]["src"], "img/part_iso.webp")
            self.assertEqual(art["images"][0]["thumb"], "img/part_iso_thumb.webp")
            self.assertEqual(art["images"][1]["src"], "img/part_front.png")
            self.assertEqual(art["images"][1]["thumb"], "img/part_front.png")

            (outdir / "part.3mf").unlink()
            with mock.patch.object(site_assets, "mesh_stats", return_value=None):
                art_stl = site_assets._collect_artifact_ctx("part", "Part", outdir, None)
            self.assertEqual(art_stl["model"], "models/part.stl")
            self.assertEqual(art_stl["modelFile"], "part.stl")
            self.assertIsNone(art_stl["maxBed"])

    def test_build_project_ctx_propagates_max_bed_og_image_mass_and_singular_part(self):
        with tempfile.TemporaryDirectory() as tmp:
            projdir = Path(tmp) / "demo"
            outdir = projdir / "output"
            outdir.mkdir(parents=True)
            (projdir / "demo.scad").write_text("size = 10; // box size\ncube(size);\n", encoding="utf-8")
            (outdir / "demo.stl").write_bytes(b"stl")
            (outdir / "demo.3mf").write_bytes(b"3mf")
            (outdir / "demo_iso.webp").write_bytes(b"webp")
            (outdir / "demo_iso_thumb.webp").write_bytes(b"thumb")
            (outdir / "demo_iso.png").write_bytes(b"png")
            (outdir / "demo-sub.stl").write_bytes(b"stl")
            (outdir / "demo-sub_iso.webp").write_bytes(b"webp")

            meta = {
                "title": "Demo part",
                "description": "Test fixture",
                "status": "wip",
                "printed": False,
                "tags": ["test"],
                "print": {"material": "PLA", "supports": False, "max_bed": [256, 256, 256]},
                "bom": [],
                "links": [],
                "parts": [
                    {
                        "name": "sub",
                        "defines": ['part="sub"'],
                        "render_only": False,
                        "max_bed": [180, 180, 180],
                    }
                ],
            }
            fake_stats = {
                "bbox": "10.0 × 10.0 × 10.0 mm",
                "volume": "1.0 cm³",
                "triangles": "12",
                "bodies": 1,
                "watertight": True,
                "estMass": "~1.2 g",
                "estMassMaterial": "PLA",
            }
            with mock.patch.object(site_assets, "mesh_stats", return_value=fake_stats):
                ctx = site_assets.build_project_ctx(projdir, meta, "owner/repo")

            self.assertEqual(ctx["ogImage"], "img/demo_iso.png")
            self.assertEqual(ctx["ogImageFile"], "demo_iso.png")
            self.assertEqual(ctx["facts"]["est_mass"], "~1.2 g")
            self.assertEqual(ctx["facts"]["est_mass_material"], "PLA")
            self.assertEqual(ctx["primary"]["label"], "Part")
            self.assertIn("10.0 × 10.0 × 10.0 mm", ctx["specSummary"])

            with mock.patch.object(site_assets, "mesh_stats", return_value={**fake_stats, "bodies": 3}):
                combined = site_assets.build_project_ctx(projdir, meta, "owner/repo")
            self.assertEqual(combined["stages"][0]["label"], "All parts")
            self.assertIn("3 parts", combined["specSummary"])
            self.assertNotIn("10.0 × 10.0 × 10.0 mm", combined["specSummary"])
            self.assertEqual(ctx["stages"][0]["model"], "models/demo.3mf")
            self.assertEqual(ctx["stages"][0]["maxBed"], [256.0, 256.0, 256.0])
            self.assertEqual(ctx["stages"][1]["model"], "models/demo-sub.stl")
            self.assertEqual(ctx["stages"][1]["maxBed"], [180.0, 180.0, 180.0])

    def test_assembly_stage_gets_a_model_but_no_download(self):
        with tempfile.TemporaryDirectory() as tmp:
            projdir = Path(tmp) / "demo"
            outdir = projdir / "output"
            outdir.mkdir(parents=True)
            (projdir / "demo.scad").write_text("cube(10);\n", encoding="utf-8")
            for f in ("demo.stl", "demo.3mf", "demo_iso.webp", "demo-assembly.3mf", "demo-assembly_iso.webp"):
                (outdir / f).write_bytes(b"x")
            meta = {
                "title": "Demo", "description": "", "status": "wip", "printed": False, "tags": [], "print": {},
                "bom": [], "links": [],
                "parts": [{"name": "assembly", "defines": ['part="assembly"'], "render_only": True}],
            }
            with mock.patch.object(site_assets, "mesh_stats", return_value=None):
                ctx = site_assets.build_project_ctx(projdir, meta, None)
                (outdir / "demo-assembly.3mf").unlink()
                without = site_assets.build_project_ctx(projdir, meta, None)

            stage = ctx["stages"][0]
            self.assertEqual((stage["kind"], stage["model"]), ("assembly", "models/demo-assembly.3mf"))
            self.assertIsNone(stage["stl"])
            self.assertIsNone(stage["maxBed"])
            self.assertNotIn("downloads", stage)
            self.assertEqual(ctx["assemblyViews"][0]["modelFile"], "demo-assembly.3mf")
            self.assertEqual(ctx["secondaryParts"], [])
            self.assertNotIn("demo-assembly.3mf", str(ctx["primary"]))
            self.assertIsNone(without["stages"][0]["model"])
            self.assertIsNone(without["assemblyViews"][0]["modelFile"])

    def test_build_assembly_rebuilds_only_when_stale(self):
        with tempfile.TemporaryDirectory() as tmp:
            projdir = Path(tmp) / "demo"
            projdir.mkdir()
            scad = projdir / "demo.scad"
            scad.write_text("cube(10);\n", encoding="utf-8")
            task = {
                "base": "demo-assembly", "scad": scad, "projdir": projdir, "outdir": projdir / "output",
                "defines": ['part="assembly"'], "cache": {},
            }

            def export(_scad, _defines, out_path, *_flags):
                with zipfile.ZipFile(out_path, "w") as z:
                    z.writestr("3D/3dmodel.model", "<model/>" * 100)

            def build(force=False):
                base, src_hash, built = site_assets._build_assembly(task, force, "lib")
                task["cache"][f"build:{base}"] = src_hash
                return built

            with mock.patch.object(site_assets, "_export_openscad", side_effect=export):
                self.assertTrue(build())
                self.assertFalse(build())
                self.assertTrue(build(force=True))
                scad.write_text("cube(11);\n", encoding="utf-8")
                self.assertTrue(build())
            with zipfile.ZipFile(projdir / "output" / "demo-assembly.3mf") as z:
                self.assertEqual(z.read("3D/3dmodel.model"), b"<model/>" * 100)
            self.assertEqual([f.name for f in (projdir / "output").iterdir()], ["demo-assembly.3mf"])

    def test_artifacts_run_still_builds_the_assembly(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            projdir = root / "projects" / "demo"
            projdir.mkdir(parents=True)
            (projdir / "demo.scad").write_text("cube(10);\n", encoding="utf-8")
            (projdir / "project.toml").write_text(
                '[[parts]]\nname = "assembly"\ndefines = [\'part="assembly"\']\nrender_only = true\n', encoding="utf-8"
            )
            artifacts = root / "result"
            artifacts.mkdir()
            for f in ("demo.stl", "demo.3mf"):
                (artifacts / f).write_bytes(b"x")

            def run(*flags):
                exported = []

                def export(_scad, defines, out_path, *_flags):
                    exported.append((out_path.name, defines))
                    with zipfile.ZipFile(out_path, "w") as z:
                        z.writestr("3D/3dmodel.model", "<model/>")

                with (
                    mock.patch.object(site_assets, "_export_openscad", side_effect=export),
                    mock.patch.object(site_assets, "_run_render_job", side_effect=lambda j: (j["project"], j["cache_key"], j["hash"])),
                    mock.patch.object(site_assets, "mesh_stats", return_value=None),
                    mock.patch.object(site_assets, "log") as log,
                ):
                    argv = ["--root", tmp, "--manifest", str(root / "m.json"), "--artifacts", str(artifacts), *flags]
                    self.assertEqual(site_assets.main(argv), 0)
                self.assertNotIn("falling back", str(log.mock_calls))
                return exported

            self.assertEqual(run("--skip-render"), [])
            self.assertEqual(run(), [("demo-assembly.3mf", ['part="assembly"'])])
            self.assertEqual(run(), [])  # cached

    def test_failed_run_does_not_leave_a_stale_build_marked_current(self):
        with tempfile.TemporaryDirectory() as tmp:
            projdir = Path(tmp) / "projects" / "demo"
            projdir.mkdir(parents=True)
            (projdir / "demo.scad").write_text("cube(10);\n", encoding="utf-8")
            outdir = projdir / "output"
            outdir.mkdir()
            site_assets._save_cache(outdir, {"build:demo": "old", "build:other": "kept"})
            argv = ["--root", tmp, "--manifest", str(Path(tmp) / "m.json")]
            with (
                mock.patch.object(site_assets, "_export_openscad", side_effect=RuntimeError("boom")),
                self.assertRaises(RuntimeError),
            ):
                site_assets.main(argv)
            self.assertEqual(site_assets._load_cache(outdir), {"build:other": "kept"})

    def test_extract_params_stops_at_the_derived_group(self):
        with tempfile.TemporaryDirectory() as tmp:
            scad = Path(tmp) / "demo.scad"
            scad.write_text("/* [Body] */\nw = 10; // width\n// --- derived (mm) ---\nhalf = w / 2;\n", encoding="utf-8")
            self.assertEqual([p["name"] for p in site_assets.extract_params(scad)], ["w"])

    def test_placeholder_images_creates_missing_without_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            projdir = Path(tmp) / "demo"
            outdir = projdir / "output"
            outdir.mkdir(parents=True)
            existing = b"existing-image-bytes"
            (outdir / "demo_iso.png").write_bytes(existing)
            meta = {"parts": [{"name": "cap", "defines": ['part="cap"'], "render_only": False}]}
            site_assets._ensure_placeholder_images([(projdir, meta, outdir, {})])
            # Existing render untouched; missing part image created as valid PNG.
            self.assertEqual((outdir / "demo_iso.png").read_bytes(), existing)
            self.assertTrue((outdir / "demo-cap_iso.png").read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))


if __name__ == "__main__":
    unittest.main()
