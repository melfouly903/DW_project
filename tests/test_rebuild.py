import sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src/ingestion"))
from src.cleaning import noaa_cleaning
import wikipedia_scraper as ws


class RebuildRules(unittest.TestCase):
    def test_noaa_tenths_missing_and_quality_flag(self):
        # synthetic line: day 1 = 25.3, day 2 = flagged, the rest missing
        slots = "  253   " + "  999 D " + "-9999   " * 29
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "x.dly"
            path.write_text("EG000000001" + "202001" + "TMAX" + slots + "\n", encoding="ascii")
            obs, issues, counts = noaa_cleaning.parse_dly(path, "EG000000001", "Test", "TEST")
        self.assertEqual([(o["value"], o["quality_flag"]) for o in obs], [(25.3, ""), (99.9, "D")])
        self.assertEqual((counts["value_slots"], counts["missing_sentinel"], issues), (31, 29, []))

    def test_monthly_extreme_is_not_daily_mean(self):
        self.assertEqual(ws.classify_label("Mean maximum °C (°F)"), "monthly_extreme_max")
        self.assertEqual(ws.classify_label("Mean daily maximum °C (°F)"), "tmax_mean")
        self.assertEqual(ws.classify_label("Mean minimum °C (°F)"), "monthly_extreme_min")
        self.assertEqual(ws.classify_label("Mean daily minimum °C (°F)"), "tmin_mean")


if __name__ == "__main__":
    unittest.main()
