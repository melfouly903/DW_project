"""Builds SYNTHETIC Wikipedia-like HTML pages for testing the scraper without internet.

The pages copy the structure of real Wikipedia climate tables ("Climate data for ..." title row,
Month row, th label + td cells such as '18.9<br>(66.0)', footnote <sup>, 'Source:' row, <ol class=references>)
but the NUMBERS ARE INVENTED. They live in tests/fixtures only and must never be copied to data/.
"""
from pathlib import Path
import json

FIX = Path(__file__).resolve().parent / "fixtures"
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
MINUS = "\u2212"

# city -> invented series (deg C, mm) + layout switches
SPEC = {
    "Cairo": dict(title="Cairo", table_title="Climate data for Cairo (Cairo International Airport) 1991–2020, extremes 1882–present",
                  tmax=[19.0, 20.5, 24.0, 28.0, 32.0, 34.5, 35.0, 35.0, 33.5, 30.0, 25.0, 20.5],
                  tmin=[9.0, 10.0, 12.5, 15.5, 19.0, 21.5, 23.0, 23.0, 21.5, 18.5, 14.5, 10.5],
                  prcp=[5.0, 3.0, 3.5, 1.0, 0.5, 0.0, 0.0, 0.0, 0.0, 0.5, 3.0, 4.5],
                  source="NOAA", koppen="BWh", extra_table=False),
    "Alexandria": dict(title="Alexandria", table_title="Climate data for Alexandria (Nouzha Airport) 1991–2020",
                       tmax=[18.5, 19.0, 21.0, 24.0, 27.0, 29.5, 31.0, 31.5, 30.5, 28.0, 24.0, 20.0],
                       tmin=[9.5, 9.5, 11.0, 14.0, 17.5, 21.0, 23.0, 23.5, 22.0, 18.5, 14.5, 11.0],
                       prcp=[47.0, 25.0, 15.0, 5.0, 2.0, 0.0, 0.0, 0.0, 1.0, 9.0, 31.0, 47.0],
                       source="NOAA", koppen="BWh", extra_table=True),
    "Aswan": dict(title="Aswan", table_title="Climate data for Aswan (Aswan Airport) 1991–2020, extremes 1901–present",
                  tmax=[23.5, 25.5, 29.5, 35.0, 39.0, 41.5, 41.5, 41.0, 39.0, 35.5, 29.5, 25.0],
                  tmin=[9.5, 10.5, 14.0, 19.0, 23.0, 25.5, 26.0, 26.0, 24.0, 20.5, 15.0, 10.5],
                  prcp=[0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0],
                  source="NOAA", koppen="BWh", extra_table=False, fahrenheit_first=True),
    "Hurghada": dict(title="Hurghada", table_title="Climate data for Hurghada 1991–2020",
                     tmax=[21.5, 22.5, 25.0, 29.5, 33.5, 35.5, 36.5, 36.0, 34.0, 31.0, 26.5, 22.5],
                     tmin=[11.0, 12.0, 14.5, 18.0, 21.5, 24.0, 25.5, 25.5, 23.5, 20.0, 16.0, 12.5],
                     prcp=[1.0, 1.0, 1.0, 0.5, 0.0, 0.0, 0.0, 0.0, 0.0, 0.5, 1.0, 1.0],
                     source="NOAA", koppen="BWh", extra_table=False),
    "Luxor": dict(title="Luxor", table_title="Climate data for Luxor (Luxor Airport) 1991–2020",
                  tmax=[23.0, 25.0, 29.0, 34.5, 38.5, 41.0, 41.5, 41.0, 38.5, 35.0, 29.0, 24.5],
                  tmin=[7.5, 9.0, 12.5, 17.5, 22.0, 24.5, 25.5, 25.0, 23.0, 19.0, 13.5, 9.0],
                  prcp=[0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.5, 0.0, 0.0],
                  source="NOAA", koppen="BWh", extra_table=False),
    "Mansoura": dict(title="Mansoura,_Egypt", table_title="Climate data for Mansoura",
                     tmax=[19, 20, 22, 26, 32, 33, 33, 33, 32, 29, 25, 20],
                     tmin=[9, 9, 11, 14, 17, 21, 23, 23, 21, 18, 14, 10],
                     prcp=[40, 24, 12, 4, 2, 0, 0, 0, 1, 6, 22, 38],
                     source="Climate-Data.org", koppen="BWh", extra_table=False),
}


def f_of(c):
    return round(c * 9 / 5 + 32, 1)


def fmt_c(c, minus=True):
    s = f"{c:g}"
    return s.replace("-", MINUS) if minus else s


def td(c, with_imperial=True, sup=""):
    inner = fmt_c(c)
    if with_imperial:
        inner += f"<br />({fmt_c(f_of(c))})"
    return f"<td style=\"background:#fff\">{inner}{sup}</td>"


def td_in(mm):
    return f"<td>{mm:g}<br />({mm / 25.4:.1f})</td>"


def row_temp(label, values, sup_label="", fahrenheit_first=False):
    if fahrenheit_first:
        cells = "".join(f"<td>{fmt_c(f_of(v))}<br />({fmt_c(v)})</td>" for v in values)
        lab = label.replace("°C (°F)", "°F (°C)")
    else:
        cells = "".join(td(v) for v in values)
        lab = label
    year = sum(values) / 12
    year_cell = (f"<td>{fmt_c(f_of(year))}<br />({fmt_c(round(year, 1))})</td>" if fahrenheit_first else td(round(year, 1)))
    return f"<tr><th scope=\"row\">{lab}{sup_label}</th>{cells}{year_cell}</tr>"


def build_table(spec, with_footnotes=True, title=None):
    t = title or spec["table_title"]
    fn = lambda n, target: f'<sup class="reference" id="cite_ref-{n}"><a href="#cite_note-{target}">[{n}]</a></sup>' if with_footnotes else ""
    rec_high = [v + 9.0 for v in spec["tmax"]]
    rec_low = [v - 10.0 for v in spec["tmin"]]
    rec_low[0] = -1.5 if spec["source"] == "NOAA" else rec_low[0]
    fa = spec.get("fahrenheit_first", False)
    rows = [f'<tr><th colspan="14">{t}</th></tr>',
            "<tr><th scope=\"row\">Month</th>" + "".join(f"<th scope=\"col\">{m}</th>" for m in MONTHS) + "<th scope=\"col\">Year</th></tr>"]
    if spec["source"] == "NOAA":
        rows.append(row_temp("Record high °C (°F)", rec_high, fn(1, "noaa-1"), fa))
    rows.append(row_temp("Mean daily maximum °C (°F)", spec["tmax"], fa and "" or "", fa))
    rows.append(row_temp("Daily mean °C (°F)", [(a + b) / 2 for a, b in zip(spec["tmax"], spec["tmin"])], "", fa))
    rows.append(row_temp("Mean daily minimum °C (°F)", spec["tmin"], "", fa))
    if spec["source"] == "NOAA":
        rows.append(row_temp("Record low °C (°F)", rec_low, "", fa))
    prcp_cells = "".join(
        ("<td>Trace</td>" if (spec["source"] == "NOAA" and i == 5 and m == 0.0 and spec["title"] == "Cairo") else td_in(m))
        for i, m in enumerate(spec["prcp"]))
    rows.append(f"<tr><th scope=\"row\">Average precipitation mm (inches)</th>{prcp_cells}<td>{sum(spec['prcp']):g}<br />({sum(spec['prcp']) / 25.4:.1f})</td></tr>")
    rows.append('<tr><th scope="row">Average precipitation days (≥ 0.1 mm)</th>' + "".join("<td>1.0</td>" for _ in MONTHS) + "<td>12.0</td></tr>")
    rows.append('<tr><th scope="row">Average relative humidity (%)</th>' + "".join("<td>55</td>" for _ in MONTHS) + "<td>55</td></tr>")
    sun = "".join('<td>—</td>' if i == 0 else "<td>250.0*</td>" for i in range(12))
    rows.append(f'<tr><th scope="row">Mean monthly sunshine hours</th>{sun}<td>—</td></tr>')
    if spec["source"] == "NOAA":
        rows.append(f'<tr><th colspan="14"><b>Source 1:</b> NOAA{fn(1, "noaa-1")}; Voodoo Skies for extremes{fn(2, "ds-2")}</th></tr>')
        rows.append('<tr><th colspan="14"><b>Source 2:</b> Danish Meteorological Institute (sun, 1931–1960)</th></tr>')
    else:
        rows.append(f'<tr><th colspan="14">Source: Climate-Data.org{fn(3, "cd-3")}</th></tr>')
    return '<table class="wikitable mw-collapsible">' + "".join(rows) + "</table>"


def build_page(city, spec, revision):
    p = [f"<!-- SYNTHETIC TEST FIXTURE: numbers are invented -->",
         "<html><head><title>x</title><script>RLCONF={\"wgRevisionId\":%d};</script></head><body>" % revision,
         f"<h1>{city}</h1><p>Intro text.</p>",
         '<div class="mw-heading mw-heading2"><h2 id="Climate">Climate</h2></div>',
         f"<p>{city} has a hot desert climate (Köppen climate classification {spec['koppen']}), with rare rainfall"
         f" and a highest recorded temperature of 47.5 °C and a lowest of {MINUS}1.5 °C.<sup class=\"reference\"><a href=\"#cite_note-noaa-1\">[1]</a></sup>"
         " Winters are mild; the khamsin brings sandstorms in spring.</p>",
         '<div class="mw-heading mw-heading3"><h3 id="Data">Data</h3></div><p>Rainfall is highest in winter.</p>',
         build_table(spec)]
    if spec["extra_table"]:
        alt = dict(spec, table_title="Climate data for Alexandria (Borg El Arab Airport) 1961–1990")
        p.append(build_table(alt, with_footnotes=False))
    p += ['<div class="mw-heading mw-heading2"><h2 id="Demographics">Demographics</h2></div><p>Other section; has 5 °C nowhere.</p>',
          '<ol class="references">',
          '<li id="cite_note-noaa-1"><span class="reference-text">"World Meteorological Organization Climate Normals 1991–2020". NOAA. Retrieved 2023.</span></li>',
          '<li id="cite_note-ds-2"><span class="reference-text">"Voodoo Skies: record temperatures". Retrieved 2013.</span></li>',
          '<li id="cite_note-cd-3"><span class="reference-text">"Climate: Mansoura". Climate-Data.org. Retrieved 13 August 2013.</span></li>',
          "</ol></body></html>"]
    return "\n".join(p)


def main():
    FIX.mkdir(parents=True, exist_ok=True)
    for i, (city, spec) in enumerate(SPEC.items()):
        (FIX / f"{city.lower()}.html").write_text(build_page(city, spec, 1000 + i), encoding="utf-8")
    (FIX / "robots.txt").write_text("User-agent: *\nAllow: /\n", encoding="utf-8")
    (FIX / "spec.json").write_text(json.dumps(SPEC, ensure_ascii=False, indent=1), encoding="utf-8")
    print("fixtures written to", FIX)


if __name__ == "__main__":
    main()
