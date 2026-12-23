"""Aggregation: monthly and yearly summaries, missing-day counts and days above 40 °C (Cairo and Aswan)."""
import pandas as pd
from src.utils.settings import HOT_C, MAX_MISSING
from src.transformation import date_transform

def summarise(x,keys):
    # min_count=1: a period with no rainfall observations stays empty instead of becoming 0 mm
    g=x.groupby(keys)
    out=g.agg(tmax_mean_c=("tmax_c","mean"),tmin_mean_c=("tmin_c","mean"),
              tmax_observed_days=("tmax_c","count"),tmin_observed_days=("tmin_c","count"),prcp_observed_days=("prcp_mm","count"))
    out["prcp_total_mm"]=g.prcp_mm.sum(min_count=1)
    return out.reset_index()


def aggregate(final):
    """final daily dataset -> (monthly, yearly, hot). Missing TMAX is never counted as a cool day."""
    # Monthly/yearly summaries
    x=date_transform.add_calendar_columns(final); x["date"]=date_transform.parse_dates(x["date"])
    monthly=summarise(x,["city","source","year","month"])
    monthly["season"]=monthly.month.map(date_transform.SEASONS)
    yearly=summarise(x,["city","source","year"])
    x["hot"]=(x.tmax_c>HOT_C).astype(float).where(x.tmax_c.notna())
    yearly=yearly.merge(x.groupby(["city","source","year"],as_index=False).hot.sum(min_count=1).rename(columns={"hot":"days_above_40c"}),
                        on=["city","source","year"],how="left")
    # a year inside a station's record with no rows at all must show up as a gap, not vanish
    span=yearly.groupby(["city","source"]).year.agg(["min","max"])
    grid=pd.DataFrame([(c,src,y) for (c,src),r in span.iterrows() for y in range(r["min"],r["max"]+1)],columns=["city","source","year"])
    yearly=grid.merge(yearly,on=["city","source","year"],how="left")
    days=pd.to_datetime(yearly.year.astype(str)+"-12-31").dt.dayofyear
    for col in ["tmax","tmin","prcp"]:
        yearly[f"{col}_observed_days"]=yearly[f"{col}_observed_days"].fillna(0).astype(int)
        yearly[f"{col}_missing_days"]=days-yearly[f"{col}_observed_days"]
        yearly[f"{col}_too_many_missing"]=yearly[f"{col}_missing_days"]/days>MAX_MISSING
    hot=yearly[yearly.city.isin(["Cairo","Aswan"]) & (yearly.tmax_observed_days>0)][
        ["city","source","year","days_above_40c","tmax_observed_days","tmax_missing_days","tmax_too_many_missing"]
        ].rename(columns={"tmax_observed_days":"valid_tmax_days"}).astype({"days_above_40c":int})
    return monthly,yearly,hot
