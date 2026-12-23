"""Tests for the Person 3 code. Run from the project root:   python tests/test_wikipedia.py

They use SYNTHETIC pages from tests/fixtures (numbers invented) and a local fake server, so they
need no internet. Nothing here writes into the real data/ folders: every pipeline test runs in a
temporary copy of the project.
"""
from __future__ import annotations

import hashlib
import json
import math
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

import pandas as pd
from bs4 import BeautifulSoup

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "src/ingestion"))
sys.path.insert(0, str(ROOT / "src/features"))
sys.path.insert(0, str(HERE))
import wikipedia_scraper as ws  # noqa: E402
import text_features as tf  # noqa: E402
import local_server  # noqa: E402


class CellParsing(unittest.TestCase):
    def test_metric_and_imperial(self):
        r = ws.parse_cell("19.9 (67.8)")
        self.assertEqual((r["first"], r["second"], r["flag"]), (19.9, 67.8, ""))

    def test_real_minus_sign_and_nbsp(self):
        r = ws.parse_cell("\u22121.5\u00a0(29.3)")
        self.assertEqual((r["first"], r["second"]), (-1.5, 29.3))

    def test_symbol_is_kept_not_lost(self):
        r = ws.parse_cell("250.0*")
        self.assertEqual((r["first"], r["symbols"]), (250.0, "*"))

    def test_missing_trace_less_than_unparsed(self):
        self.assertEqual(ws.parse_cell("\u2014")["flag"], "missing")
        self.assertEqual(ws.parse_cell("Trace")["flag"], "trace")
        self.assertEqual(ws.parse_cell("<0.1")["flag"], "less_than")
        self.assertEqual(ws.parse_cell("abc")["flag"], "unparsed")

    def test_thousands_comma(self):
        self.assertEqual(ws.parse_cell("1,234.5")["first"], 1234.5)


class UnitsAndLabels(unittest.TestCase):
    def test_celsius_first(self):
        self.assertEqual(ws.detect_units("Record high \u00b0C (\u00b0F)"), ["C", "F"])

    def test_fahrenheit_first(self):
        u = ws.detect_units("Mean daily maximum \u00b0F (\u00b0C)")
        s = ws.split_metric_imperial("tmax_mean", u, 74.3, 23.5)
        self.assertEqual((s["metric"], s["imperial"]), (23.5, 74.3))

    def test_threshold_in_brackets_is_not_a_unit(self):       # bug found in review: days were read as mm
        self.assertNotIn("mm", ws.detect_units("Average precipitation days (\u2265 0.1 mm)"))
        s = ws.split_metric_imperial("prcp_days", ["days"], 3.0, math.nan)
        self.assertEqual((s["metric"], s["metric_unit"]), (3.0, "days"))

    def test_percent_unit(self):
        self.assertEqual(ws.detect_units("Average relative humidity (%)"), ["%"])

    def test_mismatch_is_flagged(self):
        s = ws.split_metric_imperial("tmax_mean", ["C", "F"], 20.0, 80.0)      # 80 F is 26.7 C
        self.assertTrue(s["mismatch"])

    def test_only_fahrenheit_is_converted_and_flagged(self):
        s = ws.split_metric_imperial("tmax_mean", ["C", "F"], math.nan, 68.0)
        self.assertEqual((s["metric"], s["converted"]), (20.0, True))

    def test_inches_to_mm(self):
        s = ws.split_metric_imperial("prcp", ["mm", "in"], math.nan, 1.0)
        self.assertEqual((s["metric"], s["converted"]), (25.4, True))

    def test_element_classification(self):
        for label, el in [("Record high \u00b0C (\u00b0F)", "record_high"), ("Mean daily maximum \u00b0C (\u00b0F)", "tmax_mean"),
                          ("Average high \u00b0C (\u00b0F)", "tmax_mean"), ("Daily mean \u00b0C (\u00b0F)", "tmean"),
                          ("Mean daily minimum \u00b0C (\u00b0F)", "tmin_mean"), ("Average low \u00b0C (\u00b0F)", "tmin_mean"),
                          ("Average precipitation mm (inches)", "prcp"), ("Average precipitation days (\u2265 0.1 mm)", "prcp_days"),
                          ("Average relative humidity (%)", "rel_humidity"), ("Percent possible sunshine", "sunshine_pct"),
                          ("Mean monthly sunshine hours", "sunshine_hours")]:
            self.assertEqual(ws.classify_label(label), el, label)

    def test_title_parsing(self):
        t = ws.parse_title("Climate data for Cairo (Cairo International Airport) 1991\u20132020, extremes 1882\u2013present")
        self.assertEqual((t["period_start"], t["period_end"], t["extremes_start"]), (1991, 2020, 1882))
        t = ws.parse_title("Climate data for Mansoura")
        self.assertIsNone(t["period_start"])


class TextFeatures(unittest.TestCase):
    def test_koppen_ignores_the_word_As(self):
        self.assertEqual(tf.koppen_code("As noted, the K\u00f6ppen climate classification is BWh here."), "BWh")

    def test_semi_arid_is_not_also_arid(self):
        d = tf.text_features("It has a hot semi-arid climate.")["climate_descriptors"].split(";")
        self.assertIn("semi-arid", d)
        self.assertNotIn("arid", d)

    def test_temperatures_in_text(self):
        f = tf.text_features("Record 47.5 \u00b0C and low of \u22121.5 \u00b0C. Rain is rare.")
        self.assertEqual((f["max_temperature_in_text_c"], f["min_temperature_in_text_c"], f["says_rain_rare"]), (47.5, -1.5, True))

    def test_section_finder_new_and_old_markup_and_h3(self):
        new = '<div class="mw-heading mw-heading3"><h3 id="Climate">Climate</h3></div><p>Hot desert.</p>' \
              '<div class="mw-heading mw-heading2"><h2 id="Other">Other</h2></div><p>Nope.</p>'
        old = '<h2><span class="mw-headline" id="Climate">Climate</span></h2><p>Hot desert.</p><h2><span id="x">x</span></h2><p>Nope.</p>'
        none = "<p>The K\u00f6ppen system gives BWh.</p><p>Unrelated.</p>"
        for html in (new, old):
            self.assertEqual(tf.climate_section_text(BeautifulSoup(html, "lxml")), "Hot desert.")
        self.assertIn("BWh", tf.climate_section_text(BeautifulSoup(none, "lxml")))     # fallback


class PipelineWithFakeServer(unittest.TestCase):
    """Copy the project to a temp folder, run the real scripts, check the behaviour that is graded."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        for d in ("src", "tests"):
            shutil.copytree(ROOT / d, cls.tmp / d, ignore=shutil.ignore_patterns("__pycache__"))
        (cls.tmp / "data/raw/wikipedia").mkdir(parents=True)
        cls.srv = local_server.start(0)
        cls.base = f"http://127.0.0.1:{cls.srv.server_address[1]}/wiki/"

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def run_scraper(self, *extra):
        return subprocess.run([sys.executable, "src/ingestion/wikipedia_scraper.py", "--base-url", self.base,
                               "--contact", "test@example.edu", "--delay", "1", *extra],
                              cwd=self.tmp, capture_output=True, text=True)

    def test_1_download_is_polite_and_cached(self):
        local_server.Handler.log.clear()
        r = self.run_scraper()
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        log = list(local_server.Handler.log)
        paths = [p for _, p, _ in log]
        self.assertEqual(paths[0], "/robots.txt")                         # robots.txt is read first
        self.assertEqual(len([p for p in paths if p.startswith("/wiki/")]), 6)   # one request per page
        gaps = [b[0] - a[0] for a, b in zip(log, log[1:])]
        self.assertGreaterEqual(min(gaps), 0.95, gaps)                    # >= 1 second between requests
        self.assertTrue(all("test@example.edu" in ua for _, _, ua in log))  # descriptive User-Agent with contact
        local_server.Handler.log.clear()
        r2 = self.run_scraper()                                           # second run: cache only
        self.assertEqual(r2.returncode, 0, r2.stderr[-800:])
        self.assertEqual(local_server.Handler.log, [], "second run must not touch the network")

    def test_2_outputs_and_hashes(self):
        self.run_scraper() if not (self.tmp / "data/interim/wikipedia_climate_monthly.csv").exists() else None
        man = pd.read_csv(self.tmp / "data/raw/wikipedia/MANIFEST_wikipedia.csv")
        self.assertEqual(len(man), 6)
        for _, r in man.iterrows():
            self.assertEqual(hashlib.sha256((self.tmp / r["file"]).read_bytes()).hexdigest(), r["sha256"])
        m = pd.read_csv(self.tmp / "data/interim/wikipedia_climate_monthly.csv")
        self.assertEqual(len(m), 7 * 12)                                  # 6 cities, Alexandria has 2 tables
        self.assertEqual(m[m["is_primary_table"]].groupby("city").size().tolist(), [12] * 6)
        self.assertTrue(m.loc[m.is_primary_table, "wiki_prcp_days"].notna().all())

    def test_3_offline_rerun_is_identical(self):
        self.run_scraper()
        a = (self.tmp / "data/interim/wikipedia_climate_monthly.csv").read_bytes()
        r = subprocess.run([sys.executable, "src/ingestion/wikipedia_scraper.py", "--offline"], cwd=self.tmp, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        self.assertEqual(a, (self.tmp / "data/interim/wikipedia_climate_monthly.csv").read_bytes())

    def test_4_text_features_and_validation(self):
        self.run_scraper()
        r = subprocess.run([sys.executable, "src/features/text_features.py"], cwd=self.tmp, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        f = pd.read_csv(self.tmp / "data/interim/wikipedia_text_features.csv")
        self.assertEqual(len(f), 6)
        self.assertTrue((f["koppen_code"] == "BWh").all())
        v = subprocess.run([sys.executable, "src/validation/validate_wikipedia.py"], cwd=self.tmp, capture_output=True, text=True)
        self.assertEqual(v.returncode, 0, v.stdout[-1500:])

    def test_5_validation_detects_tampering(self):
        self.run_scraper()
        raw = self.tmp / "data/raw/wikipedia/cairo_cairo.html"
        original = raw.read_bytes()
        raw.write_bytes(original + b"<!-- edited -->")
        v = subprocess.run([sys.executable, "src/validation/validate_wikipedia.py"], cwd=self.tmp, capture_output=True, text=True)
        raw.write_bytes(original)
        self.assertEqual(v.returncode, 1)
        self.assertIn("raw_html_matches_manifest_sha256", v.stdout)
        rep = (self.tmp / "reports/wikipedia_validation_report.md").read_text(encoding="utf-8")
        self.assertIn("| raw_html_matches_manifest_sha256 | error | FAIL | 1 |", rep)

    def test_6_refuses_to_download_without_contact(self):
        fresh = Path(tempfile.mkdtemp())
        try:
            shutil.copytree(ROOT / "src", fresh / "src", ignore=shutil.ignore_patterns("__pycache__"))
            r = subprocess.run([sys.executable, "src/ingestion/wikipedia_scraper.py", "--base-url", self.base],
                               cwd=fresh, capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("contact", (r.stdout + r.stderr).lower())
        finally:
            shutil.rmtree(fresh, ignore_errors=True)


class CompareLogic(unittest.TestCase):
    def setUp(self):
        sys.path.insert(0, str(ROOT / "src/integration"))
        import compare_wikipedia as cw
        self.cw = cw

    def _daily(self, days_missing):
        d = pd.DataFrame({"date": pd.date_range("2000-01-01", "2000-01-31")})
        d["city"], d["tmax_c"], d["tmin_c"], d["prcp_mm"] = "X", 20.0, 10.0, 1.0
        d.loc[d.index[:days_missing], ["tmax_c", "tmin_c", "prcp_mm"]] = math.nan
        return d

    def test_month_with_too_many_missing_days_is_not_valid(self):
        ok = self.cw.monthly_stats(self._daily(6))      # 25 of 31 days = 80.6 %  -> valid
        bad = self.cw.monthly_stats(self._daily(7))     # 24 of 31 days = 77.4 %  -> not valid
        self.assertEqual(ok["tmax_mean"].iloc[0], 20.0)
        self.assertTrue(math.isnan(bad["tmax_mean"].iloc[0]))

    def test_precipitation_is_scaled_to_the_month(self):
        s = self.cw.monthly_stats(self._daily(0))
        self.assertAlmostEqual(s["prcp_month_mm"].iloc[0], 31.0)

    def test_too_few_years_gives_empty_normal(self):
        rows = []
        for y in range(2000, 2005):
            m = self.cw.monthly_stats(self._daily(0).assign(date=lambda d, y=y: d["date"].apply(lambda t: t.replace(year=y))))
            rows.append(m)
        monthly = pd.concat(rows)
        c = self.cw.climatology(monthly, "S", [(2000, 2004)], min_years=10)
        self.assertTrue(c["value"].isna().all())
        c = self.cw.climatology(monthly, "S", [(2000, 2004)], min_years=5)
        self.assertEqual(c.loc[c["variable"] == "tmax", "value"].iloc[0], 20.0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
