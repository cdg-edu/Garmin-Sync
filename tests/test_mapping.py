import json
import unittest
from pathlib import Path

from garmin_upload import map_step, pace_to_mps


class PaceTests(unittest.TestCase):
    def test_seconds_per_km_to_mps(self):
        self.assertAlmostEqual(pace_to_mps(310), 1000 / 310)
        self.assertAlmostEqual(pace_to_mps(340), 1000 / 340)

    def test_invalid_pace(self):
        with self.assertRaises(ValueError):
            pace_to_mps(0)


class StepMappingTests(unittest.TestCase):
    def test_pace_range_maps_slow_speed_first(self):
        result = map_step({"tipo": "carrera", "duracion_s": 60,
                           "ritmo_s_km": {"min": 310, "max": 340}}, 1)
        self.assertEqual(result["targetType"]["workoutTargetTypeKey"], "pace.zone")
        self.assertAlmostEqual(result["targetValueOne"], 1000 / 340)
        self.assertAlmostEqual(result["targetValueTwo"], 1000 / 310)

    def test_repeat_order_and_description(self):
        result = map_step({"tipo": "repetir", "veces": 2, "pasos": [
            {"tipo": "intervalo", "duracion_s": 30, "nota": "cue"},
            {"tipo": "recuperacion", "duracion_s": 60}]}, 3)
        self.assertEqual(result["numberOfIterations"], 2)
        self.assertEqual([x["stepType"]["stepTypeKey"] for x in result["workoutSteps"]], ["interval", "recovery"])
        self.assertEqual(result["workoutSteps"][0]["description"], "cue")
        self.assertNotIn("targetValueOne", result["workoutSteps"][1])


if __name__ == "__main__":
    unittest.main()
