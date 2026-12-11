"""Run: python -m unittest discover tests"""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "renpy"))
sys.path.insert(0, str(ROOT / "editor"))

import isolevel  # noqa: E402
from server import dump_level, validate_level  # noqa: E402

ASSETS = ROOT / "example" / "assets" / "assets.json"
LEVELS = sorted((ROOT / "example" / "levels").glob("*.json"))


class LevelFiles(unittest.TestCase):
    def setUp(self):
        self.manifest = isolevel.load_manifest(str(ASSETS))

    def test_levels_load_and_reference_known_assets(self):
        self.assertTrue(LEVELS)
        for path in LEVELS:
            level = isolevel.load_level(str(path))
            for layer, grid in level.layers.items():
                for row in grid:
                    for asset in filter(None, row):
                        self.assertIn(asset, self.manifest.assets, f"{path.name}: {asset}")
                        self.assertEqual(self.manifest.assets[asset]["layer"], layer)
            for e in level.entities:
                self.assertIn(e["type"], self.manifest.entity_types)
                self.assertTrue(level.in_bounds(e["x"], e["y"]))

    def test_files_are_in_canonical_format(self):
        for path in LEVELS:
            text = path.read_text("utf-8")
            data = json.loads(text)
            validate_level(data)
            self.assertEqual(dump_level(data), text, f"{path.name} not canonically formatted")

    def test_manifest_frames_inside_images(self):
        for asset_id in self.manifest.assets:
            for state in self.manifest.states(asset_id) or [None]:
                file, rect, anchor = self.manifest.frame(asset_id, state)
                self.assertTrue((ASSETS.parent / file).is_file(), file)
                if rect:
                    w, h = png_size(ASSETS.parent / file)
                    self.assertLessEqual(rect[0] + rect[2], w, asset_id)
                    self.assertLessEqual(rect[1] + rect[3], h, asset_id)


class Movement(unittest.TestCase):
    def setUp(self):
        self.m = isolevel.load_manifest(str(ASSETS))
        self.level = isolevel.load_level(str(ROOT / "example" / "levels" / "demo.json"))

    def test_walls_block_and_doors_open(self):
        lv, m = self.level, self.m
        self.assertTrue(lv.can_step(m, 2, 2, 3, 2))
        self.assertFalse(lv.can_step(m, 2, 1, 2, 0))          # brick wall (ne edge of 2,1)
        self.assertFalse(lv.can_step(m, 4, 1, 4, 0))          # closed door
        self.assertTrue(lv.can_step(m, 4, 1, 4, 0, open_doors={("walls_ne", 4, 1)}))
        self.assertFalse(lv.can_step(m, 6, 2, 7, 2))          # crate
        self.assertFalse(lv.can_step(m, 0, 0, -1, 0))         # off map
        self.assertEqual(lv.wall_between(m, 1, 4, 0, 4), "door_nw")

    def test_screen_roundtrip(self):
        for x, y in [(0, 0), (3, 5), (9, 7)]:
            self.assertEqual(isolevel.from_screen(*isolevel.to_screen(x, y)), (x, y))


def png_size(path):
    head = path.read_bytes()[16:24]
    return int.from_bytes(head[:4], "big"), int.from_bytes(head[4:], "big")


if __name__ == "__main__":
    unittest.main()
