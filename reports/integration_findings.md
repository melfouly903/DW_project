# Integration findings (manual interpretation)

## Key counts
The outer join has **201,802 unique city/date keys**: **62,250 matched**, **13,330 NOAA-only**, and **126,222 Open-Meteo-only**. A matched key means both sources contain the city/date; it does not mean every weather variable is populated. The report counts 8,947 matched keys without a paired non-null TMAX value.

## Why keys are one-sided
All 13,330 NOAA-only keys are outside the Open-Meteo date span for that city. Open-Meteo-only keys include 111,720 outside the NOAA first/last date span (including all Mansoura dates) and 14,502 dates inside the NOAA span for which NOAA has no row. NOAA's cleaned daily table is sparse: a missing day is not represented as a row. Open-Meteo has a regular daily sequence for each city.

## Per-city temperature bias
Differences below are NOAA minus Open-Meteo. TMAX is negative for Alexandria (-0.948°C) and Cairo (-0.587°C), and positive for Aswan (+0.983°C), Hurghada (+2.874°C), and Luxor (+0.067°C). TMIN is positive for Alexandria (+0.106°C) and Cairo (+1.432°C), and negative for Aswan (-0.799°C), Hurghada (-0.866°C), and Luxor (-1.079°C). Thus pooled bias conceals city-specific differences.

## Three large precipitation differences investigated
The surrounding matched days in `matched_comparison.csv` show:
- **Hurghada, 2001-05-05:** NOAA 120.9 mm versus ERA5 0.0 mm; adjacent days shown (May 3–4 and May 6–7) have NOAA missing/0 and ERA5 0.0. The isolated spike is a possible local event or station anomaly; **unexplained** from available evidence.
- **Alexandria, 2004-12-12:** NOAA 102.1 mm versus ERA5 0.0 mm; the two days before are 0.0/0.0 and following days are 0.0 versus 0.4 and 0.3 mm. It is an isolated spike; **unexplained**, not enough evidence to call it a confirmed storm.
- **Aswan, 1997-10-15:** NOAA 99.0 mm versus ERA5 0.0 mm; adjacent NOAA values are 0.0, 0.0 and 0.0, then 9.0 mm on Oct 17, while ERA5 is 0.0 throughout. This is **unexplained**; the single-day discrepancy could be a localized event, reporting issue, or reanalysis limitation. None of these observations was deleted.

## Precipitation wet-day agreement
Using >=1 mm as a wet day, the share of NOAA wet days also wet in ERA5 is Alexandria 41.0%, Aswan 13.8%, Cairo 26.6%, Hurghada 29.4%, and Luxor 50.0% (Luxor has only four NOAA wet days among 212 paired days). The share of ERA5 wet days also wet in NOAA is 66.1%, 6.7%, 43.3%, 47.6%, and 66.7%, respectively. Small event counts make several percentages unstable. Day-level precipitation agreement is weak, especially in arid Aswan; this is expected to be sensitive to station-versus-grid differences and rare localized events.

## Limitations
NOAA station point observations and ERA5 grid-cell estimates are not interchangeable. Returned ERA5 cells are coarser than station locations. Luxor's selected NOAA station is about 58 km from the city, limiting city-level interpretation. Mansoura is Open-Meteo-only because no NOAA station was selected. NOAA daily rows are sparse and missing dates do not appear as explicit null rows.
