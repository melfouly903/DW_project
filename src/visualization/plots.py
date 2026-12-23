"""The six required figures (drawn with DataFrame.plot / Series.plot) and the notes computed from them."""
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from src.utils.settings import INTERIM, REPORTS, MONTHS, VALUES
from src.cleaning.general_cleaning import daily_before_cleaning


def _legend_on_top(ax):
    """Keep the legend above the lines instead of on top of the 1940s data."""
    ax.legend(title="City",ncol=3,loc="upper left",frameon=False)
    ax.margins(y=0.12)
    return ax

def save_figure(ax,title,xlabel,ylabel,name):
    ax.set_title(title); ax.set_xlabel(xlabel); ax.set_ylabel(ylabel)
    ax.figure.tight_layout(); ax.figure.savefig(REPORTS/"figures"/name,dpi=150); plt.close(ax.figure)

def plots(final,yearly,hot,n,o):
    """The six required figures, all drawn with DataFrame.plot / Series.plot. Returns the numbers behind them."""
    facts={}
    d=yearly[yearly.source=="Open-Meteo"].pivot(index="year",columns="city",values="tmax_mean_c").sort_index(axis=1)
    save_figure(_legend_on_top(d.plot(figsize=(11,6))),"Yearly average daily maximum temperature by city (Open-Meteo ERA5)",
                "Year","Average TMAX (°C)","figure1_yearly_tmax_by_city.png")
    facts["warming"]=(d.loc[1991:2020].mean()-d.loc[1940:1969].mean()).sort_values(ascending=False)
    d=hot[hot.source=="Open-Meteo"].pivot(index="year",columns="city",values="days_above_40c")
    ax=d.plot(kind="bar",figsize=(14,5),width=0.85)
    ax.set_xticks(range(0,len(d),5),d.index[::5],rotation=0)
    save_figure(ax,"Days above 40 °C per year, Aswan and Cairo (Open-Meteo ERA5)","Year","Days with TMAX > 40 °C","figure2_extreme_heat_days.png")
    facts["hot"]=(d.loc[1940:1969].mean(),d.loc[1996:2025].mean())
    w=pd.read_csv(INTERIM/"wikipedia_vs_sources_monthly.csv")
    w=w[(w.city=="Cairo")&(w.variable=="tmax")&w.is_primary_table.astype(str).eq("True")].sort_values("month_num")
    d=w.set_index("month")[["open_meteo_value","wiki_value"]].rename(columns={"open_meteo_value":"Open-Meteo daily data","wiki_value":"Wikipedia average"}).loc[MONTHS]
    period=f"{int(w.period_start.iloc[0])}–{int(w.period_end.iloc[0])}"
    save_figure(d.plot(kind="bar",figsize=(11,5),rot=0),f"Cairo monthly mean daily maximum, {period}: data vs Wikipedia",
                "Month","Temperature (°C)","figure3_cairo_wikipedia_comparison.png")
    facts["wiki"]=(d["Wikipedia average"]-d["Open-Meteo daily data"],period)
    before=daily_before_cleaning(o); after=final
    share=pd.DataFrame({"Before cleaning":before[VALUES].isna().mean()*100,"After cleaning":after[VALUES].isna().mean()*100})
    share=share.sort_values("After cleaning")
    save_figure(share.plot(kind="barh",figsize=(9,4.5)),"Share of missing values per column, before and after cleaning",
                "Missing values (% of daily rows)","Column","figure4_missingness_before_after.png")
    facts["missing"]=(share,len(before),len(after))
    box=pd.concat([before.tmax_c.rename("Before cleaning"),after.tmax_c.rename("After cleaning")],axis=1)
    save_figure(box.plot(kind="box",figsize=(8,5)),"Daily maximum temperature before and after cleaning",
                "Dataset stage","TMAX (°C)","figure5_tmax_distribution.png")
    facts["tmax"]=box.agg(["count","min","max"])
    a=n[["city","date"]].drop_duplicates(); b=o[["city","date"]].drop_duplicates()
    j=a.merge(b,on=["city","date"],how="outer",indicator=True,validate="one_to_one")._merge.value_counts()
    counts=pd.Series({"Matched":j.get("both",0),"NOAA only":j.get("left_only",0),"Open-Meteo only":j.get("right_only",0)}).astype(int)
    save_figure(counts.sort_values(ascending=False).plot(kind="bar",figsize=(7,5),rot=0),"Main merge: NOAA and Open-Meteo city/date keys",
                "Match status","City/date keys (count)","figure6_merge_results.png")
    facts["merge"]=counts
    return facts

def write_visualization_notes(f):
    warm=", ".join(f"{c} {v:+.2f}" for c,v in f["warming"].items())
    old,new=f["hot"]; diff,period=f["wiki"]; share,nb,na=f["missing"]; t=f["tmax"]; m=f["merge"]
    removed=int(t.loc["count","Before cleaning"]-t.loc["count","After cleaning"])
    miss="; ".join(f"{c} {r['Before cleaning']:.2f}% → {r['After cleaning']:.2f}%" for c,r in share.iloc[::-1].iterrows())
    notes=[("figure1_yearly_tmax_by_city.png",f"In ERA5, the mean TMAX of 1991–2020 minus that of 1940–1969 was (°C): {warm}. This is a reanalysis estimate, not a station trend test."),
      ("figure2_extreme_heat_days.png",f"Aswan averaged {old['Aswan']:.1f} days above 40 °C per year in 1940–1969 and {new['Aswan']:.1f} in 1996–2025; Cairo went from {old['Cairo']:.1f} to {new['Cairo']:.1f}."),
      ("figure3_cairo_wikipedia_comparison.png",f"Over {period} the Wikipedia Cairo averages differ from the ERA5 monthly means by {diff.abs().mean():.2f} °C on average (largest {diff.abs().max():.2f} °C, in {diff.abs().idxmax()}). The two are different data products."),
      ("figure4_missingness_before_after.png",f"Cleaning barely changes missingness ({miss}) because only flagged values are removed and nothing is imputed."),
      ("figure5_tmax_distribution.png",f"Cleaning removed {removed} TMAX values; the range went from {t.loc['min','Before cleaning']:.1f}–{t.loc['max','Before cleaning']:.1f} °C to {t.loc['min','After cleaning']:.1f}–{t.loc['max','After cleaning']:.1f} °C."),
      ("figure6_merge_results.png",f"{m['Matched']:,} city/date keys are in both sources, {m['NOAA only']:,} only in NOAA and {m['Open-Meteo only']:,} only in Open-Meteo. A match does not mean every variable is present.")]
    text=["# Visualization notes","","Generated by the pipeline; every number is computed from the run.",""]
    for i,(name,finding) in enumerate(notes,1): text+=[f"## Figure {i}","",f"![Figure {i}](figures/{name})","",finding,""]
    (REPORTS/"visualization_notes.md").write_text("\n".join(text),encoding="utf-8")
