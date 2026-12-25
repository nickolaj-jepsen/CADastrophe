"""Unit tests for scripts/site_assets.py."""
import sys
import tempfile
import unittest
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
