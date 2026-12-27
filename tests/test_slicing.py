"""Tests for `scad slice`'s settings and first-layer checks. None of them needs Bambu Studio."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))
import project_meta  # noqa: E402
import slicing  # noqa: E402

BED = (256, 256)


def loop(x0, y0, x1, y1):
    """G-code for a rectangle, in relative extrusion as Studio writes it."""
    return [f"G1 X{x0} Y{y0} F42000"] + [f"G1 X{x} Y{y} E.5" for x, y in ((x1, y0), (x1, y1), (x0, y1), (x0, y0))]


def layer(box, brim=0, width=0.5):
    """First layer of a rectangular frame with `brim` lines around it."""
    code = ["; FEATURE: Custom", f"; LINE_WIDTH: {width}", "G1 X108 Y-0.5", "G1 X153 Y-0.5 E10", "; CHANGE_LAYER"]
    if brim:
        code.append("; FEATURE: Brim")
        for i in range(1, brim + 1):
            d = i * width
            code += loop(box[0] - d, box[1] - d, box[2] + d, box[3] + d)
    code += ["; FEATURE: Outer wall", *loop(*box), "; CHANGE_LAYER", "; FEATURE: Outer wall", *loop(0, 0, 256, 256)]
    return slicing.first_layer("\n".join(code))


class TestFirstLayer(unittest.TestCase):
    def setUp(self):
        self.zones = slicing.load_printer(REPO_ROOT, "bambu-a1")["keep_out"]

    def check(self, box, brim=0):
        problems, warnings = slicing.check_layer(layer(box, brim), box, BED, self.zones)
        return " ".join(problems), " ".join(warnings)

    def test_reads_only_the_first_layer(self):
        got = layer((50, 50, 100, 90), brim=3)
        self.assertEqual(slicing.extent(got["part"]), [49.75, 49.75, 100.25, 90.25])
        self.assertEqual(slicing.extent(got["brim"]), [48.25, 48.25, 101.75, 91.75])
        self.assertEqual(slicing.brim_lines(got), {"left": 3, "right": 3, "front": 3, "back": 3})

    def test_follows_arcs(self):
        code = "; CHANGE_LAYER\n; FEATURE: Outer wall\n; LINE_WIDTH: 0\nG1 X110 Y100\n"
        half = slicing.extent(slicing.first_layer(code + "G3 X90 Y100 I-10 J0 E1")["part"])
        np.testing.assert_allclose(half, [90, 100, 110, 110], atol=0.05)
        half = slicing.extent(slicing.first_layer(code + "G2 X90 Y100 I-10 J0 E1")["part"])
        np.testing.assert_allclose(half, [90, 90, 110, 100], atol=0.05)
        full = slicing.extent(slicing.first_layer(code + "G3 X110 Y100 I-10 J0 E1")["part"])
        np.testing.assert_allclose(full, [90, 90, 110, 110], atol=0.05)

    def test_purge_line(self):
        self.assertIn("purge line", self.check((20, 5, 230, 200))[0])
        self.assertEqual(self.check((20, 8, 230, 200)), ("", ""))
        # Only the brim reaches it.
        self.assertIn("purge line", self.check((20, 8, 230, 200), brim=4)[0])
        # A line that crosses it with both ends outside, and one that passes in front of its end.
        self.assertTrue(slicing.crosses(np.array([[90.0, 3, 180, 3, 0.5]]), [100, 0, 165, 7]))
        self.assertFalse(slicing.crosses(np.array([[90.0, 0, 99, 20, 0.5]]), [100, 0, 165, 7]))

    def test_rear_right_corner_counts_the_bounding_box(self):
        problems, warnings = self.check((20, 20, 230, 230))
        self.assertEqual(problems, "")
        self.assertIn("rear right corner", warnings)
        lines = layer((20, 20, 100, 230))
        _, warnings = slicing.check_layer(lines, (20, 20, 240, 230), BED, self.zones)
        self.assertIn("rear right corner", " ".join(warnings))

    def test_off_the_bed(self):
        self.assertEqual(self.check((1, 20, 200, 200)), ("", ""))
        self.assertIn("does not fit on the bed", self.check((1, 20, 200, 200), brim=3)[0])


class TestSettings(unittest.TestCase):
    printer = {
        "id": "test",
        "filaments": {"PLA": "pla", "PETG": "petg"},
        "settings": {"slow": {"speed": 30, "PLA": {"bed": 70}}},
    }

    def test_profile_fills_in_what_it_inherits(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "machine"
            folder.mkdir()
            for name, data in {
                "base": {"name": "base", "speed": "1", "accel": "1", "gcode": "old"},
                "template": {"name": "template", "gcode": "new"},
                "a1": {"name": "a1", "inherits": "base", "include": ["template"], "speed": "2"},
            }.items():
                (folder / f"{name}.json").write_text(json.dumps(data), encoding="utf-8")
            self.assertEqual(
                slicing.load_profile(tmp, "machine", "a1"), {"name": "a1", "speed": "2", "accel": "1", "gcode": "new"}
            )
            with self.assertRaisesRegex(slicing.SliceError, "no machine preset 'x1'"):
                slicing.load_profile(tmp, "machine", "x1")

    def test_project_settings_become_studio_settings(self):
        self.assertEqual(
            slicing.wanted_settings(
                {"walls": 4, "infill": "40–50%", "supports": False, "brim": "both", "brim_mm": 2.5, "settings": ["slow"]},
                self.printer,
                "PLA",
            ),
            {"speed": 30, "bed": 70, "wall_loops": 4, "sparse_infill_density": "40%", "enable_support": 0,
             "brim_type": "outer_and_inner", "brim_width": 2.5},
        )
        self.assertEqual(slicing.wanted_settings({"infill": 15}, self.printer, "PLA"), {"sparse_infill_density": "15%"})
        # The warmer bed is for PLA; it would be a colder one for PETG.
        self.assertEqual(slicing.wanted_settings({"settings": ["slow"]}, self.printer, "PETG"), {"speed": 30})
        for bad, message in (({"settings": ["fast"]}, "settings.fast"), ({"infill": "gyroid"}, "no number")):
            with self.assertRaisesRegex(slicing.SliceError, message):
                slicing.wanted_settings(bad, self.printer, "PLA")

    def test_a_value_studio_swapped_is_an_error(self):
        gcode = "; brim_width = 5\n; sparse_infill_density = 15%\n; speed = 30,30\n; sparse_infill_pattern = cubic\n"
        slicing.check_used({"brim_width": 5.0, "sparse_infill_density": "15%", "speed": 30}, gcode)
        with self.assertRaisesRegex(slicing.SliceError, "used cubic for sparse_infill_pattern, not 'gyriod'"):
            slicing.check_used({"sparse_infill_pattern": "gyriod"}, gcode)

    def test_changed_settings_are_listed_for_studio(self):
        process, filament = {"speed": ["50"], "wall_loops": "2"}, {"bed": ["65"]}
        changed = slicing.apply_settings({"speed": 30, "bed": 70, "wall_loops": 2}, process, filament)
        self.assertEqual(changed, {"speed": ("50", "30"), "bed": ("65", "70")})
        self.assertEqual(process, {"speed": ["30"], "wall_loops": "2", "different_settings_to_system": ["speed"]})
        self.assertEqual(filament, {"bed": ["70"], "different_settings_to_system": ["bed"]})
        with self.assertRaisesRegex(slicing.SliceError, "sped"):
            slicing.apply_settings({"sped": 1}, process, filament)

    def test_first_known_material_wins(self):
        self.assertEqual(slicing.pick_material("PLA (or PETG in hot spaces)", self.printer), "PLA")
        self.assertEqual(slicing.pick_material("petg or ASA", self.printer), "PETG")
        with self.assertRaisesRegex(slicing.SliceError, "no filament preset"):
            slicing.pick_material("TPU", self.printer)

    def test_every_project_can_be_sliced_on_every_printer(self):
        for printer_file in (REPO_ROOT / "printers").glob("*.toml"):
            printer = slicing.load_printer(REPO_ROOT, printer_file.stem)
            for project in sorted((REPO_ROOT / "projects").glob("*/project.toml")):
                meta = project_meta.load(project.parent)
                for part in [{}, *(p for p in meta["parts"] if not p["render_only"])]:
                    with self.subTest(printer=printer["id"], project=project.parent.name, part=part.get("name")):
                        cfg = {**meta["print"], **part.get("print", {})}
                        slicing.wanted_settings(cfg, printer, slicing.pick_material(cfg["material"], printer))


class TestPrintKeys(unittest.TestCase):
    def test_part_print_table_is_checked(self):
        good = {"parts": [{"name": "a", "print": {"brim": "outer", "brim_mm": 5, "center": [128, 114]}}]}
        self.assertEqual(project_meta.validate(good), ([], []))
        bad = {"parts": [{"name": "a", "print": {"brim": "wide", "center": [1], "walls": "4", "brim_width": 5}}]}
        errors, warnings = project_meta.validate(bad)
        self.assertEqual(len(errors), 3, errors)
        self.assertIn("parts[0].print", warnings[0])


if __name__ == "__main__":
    unittest.main()
