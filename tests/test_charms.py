import unittest

from pc.charms import CATALOG, calculate_plan


class CharmCatalogTest(unittest.TestCase):
    def test_loads_all_upstream_tables(self):
        self.assertEqual(len(CATALOG), 31)
        selected = CATALOG["weathered-4723"]
        self.assertEqual((selected.name, selected.slots, selected.hit_frames), ("連撃4 痛撃5 S3", 3, 1))
        self.assertEqual(CATALOG["timeworn-398518"].frame, 398518)
        self.assertEqual(CATALOG["shining-12747"].source_time, "0d 0h 7m 4s 27f")

    def test_calibrated_delay_uses_selected_target_and_reference(self):
        calibration = {"reference_frame": 1717, "reference_ms": 2000, "fps": 30, "offset_ms": -50}
        self.assertEqual(calculate_plan("weathered-4723", calibration).delay_ms, 102150)
        self.assertEqual(calculate_plan("weathered-1716", calibration | {"reference_ms": 3000}).delay_ms, 2917)

    def test_refuses_nonfinite_values_unknown_targets_and_unsafe_delays(self):
        valid = {"reference_frame": 1717, "reference_ms": 0, "fps": 30, "offset_ms": 0}
        for target, fields in (
            ("missing", valid),
            ("weathered-1716", valid),
            ("weathered-4723", valid | {"fps": float("nan")}),
            ("weathered-4723", valid | {"reference_ms": True}),
        ):
            with self.subTest(target=target, fields=fields), self.assertRaises(ValueError):
                calculate_plan(target, fields)
