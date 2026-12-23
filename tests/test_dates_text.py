"""Tests for the date module (time zone, DST, rejection) and the text tidy-up. Run: python -m unittest discover -s tests"""
import unittest
import pandas as pd
from src.transformation import date_transform as dt
from src.features.text_features import tidy_text


class Dates(unittest.TestCase):
    def test_invalid_dates_rejected_with_reason(self):
        df = pd.DataFrame({"city": ["Cairo"] * 3, "date": ["2020-02-29", "2021-02-30", "not a date"], "tmax_c": [1, 2, 3]})
        clean, bad = dt.normalise_dates(df)
        self.assertEqual(clean.date.tolist(), ["2020-02-29"])
        self.assertEqual(set(bad.reject_reason), {"invalid_date"})
        self.assertEqual(len(bad), 2)

    def test_utc_start_winter_and_summer(self):
        out = dt.local_day_start_utc(pd.Series(["2010-01-15", "2010-07-01"]))
        self.assertEqual(out.tolist(), ["2010-01-14T22:00:00Z", "2010-06-30T21:00:00Z"])   # UTC+2 / UTC+3

    def test_utc_start_on_spring_dst_day_does_not_fail(self):
        out = dt.local_day_start_utc(pd.Series(["2024-04-25", "2024-04-26", "2024-04-27"]))
        self.assertFalse(out.isna().any())

    def test_calendar_columns_and_seasons(self):
        out = dt.add_calendar_columns(pd.DataFrame({"date": ["2020-12-31", "2020-07-04"]}))
        self.assertEqual(out.season.tolist(), ["Winter", "Summer"])
        self.assertEqual(out.day_of_year.tolist(), [366, 186])


class Text(unittest.TestCase):
    def test_tidy_text_removes_spaces_around_punctuation(self):
        self.assertEqual(tidy_text("climate ( BWh according to Koppen ). Egypt ."), "climate (BWh according to Koppen). Egypt.")


class FinalFile(unittest.TestCase):
    def test_final_file_has_valid_utc_column(self):
        f = pd.read_csv("data/final/egyptian_cities_climate_history.csv", usecols=["date", "date_utc_start"])
        utc = pd.to_datetime(f.date_utc_start, utc=True)
        self.assertEqual(utc.dt.tz_convert("Africa/Cairo").dt.strftime("%Y-%m-%d").tolist(), f.date.tolist())


if __name__ == "__main__":
    unittest.main()
