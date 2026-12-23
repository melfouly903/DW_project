"""Build the final daily dataset, its data dictionary and the monthly / yearly / heat-day summaries."""
import pandas as pd
from src.utils.settings import FINAL
from src.transformation import date_transform, climate_aggregation

def transform(combined,n,o):
    # final daily source-resolved dataset is intentionally not collapsed across sources
    final=combined.copy()
    final["date"]=date_transform.parse_dates(final["date"]).dt.strftime("%Y-%m-%d")
    final["date_utc_start"]=date_transform.local_day_start_utc(final["date"])
    final=final.sort_values(["city","date","source"]).reset_index(drop=True)
    final=final[["city","date","date_utc_start"]+[c for c in final.columns if c not in ("city","date","date_utc_start")]]
    final.to_csv(FINAL/"egyptian_cities_climate_history.csv",index=False)
    dictionary=[
      ("city","object","Egyptian city","text","NOAA/Open-Meteo","Not applicable"),
      ("date","object","Local daily observation date; Open-Meteo dates use Africa/Cairo timezone","YYYY-MM-DD","NOAA/Open-Meteo","Invalid dates rejected"),
      ("date_utc_start","object","UTC instant at which the local (Africa/Cairo) calendar day starts; exact for Open-Meteo, approximate for NOAA station days","ISO 8601 UTC","derived from date","Not applicable"),
      ("source","object","Source identity; observations are not averaged across sources","text","NOAA/Open-Meteo","Not applicable"),
      ("tmax_c","float","Daily maximum air temperature","°C","NOAA station / ERA5 grid","Missing observation, not zero"),
      ("tmin_c","float","Daily minimum air temperature","°C","NOAA station / ERA5 grid","Missing observation, not zero"),
      ("prcp_mm","float","Daily precipitation sum","mm","NOAA station / ERA5 grid","Missing observation, not zero"),
      ("station_id","object","NOAA station identifier when applicable","text","NOAA","Not applicable for Open-Meteo"),
      ("station_name","object","NOAA station name when applicable","text","NOAA","Not applicable for Open-Meteo"),
      ("latitude","float","Requested location latitude for Open-Meteo","decimal degrees","Open-Meteo","Not applicable for NOAA"),
      ("longitude","float","Requested location longitude for Open-Meteo","decimal degrees","Open-Meteo","Not applicable for NOAA"),
      ("point_type","object","Location selection type","text","Open-Meteo manifest","Not applicable for NOAA"),
      ("model","object","Reanalysis model","text","Open-Meteo","Not applicable for NOAA")]
    pd.DataFrame(dictionary,columns=["column_name","data_type","description","unit","source","missing_value_meaning"]).to_csv(FINAL/"data_dictionary.csv",index=False)
    monthly,yearly,hot=climate_aggregation.aggregate(final)
    monthly.to_csv(FINAL/"monthly_climate_summary.csv",index=False)
    yearly.to_csv(FINAL/"yearly_climate_summary.csv",index=False)
    hot.to_csv(FINAL/"extreme_heat_days_cairo_aswan.csv",index=False)
    return final,monthly,yearly,hot
