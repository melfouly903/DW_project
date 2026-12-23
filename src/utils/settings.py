"""Single place for paths and every value that comes from config.yaml."""
from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parents[2]
CONFIG = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))

CITIES = list(CONFIG["cities"])
BOUNDS = CONFIG["cleaning"]
HOT_C = CONFIG["hot_day_threshold_c"]
MAX_MISSING = CONFIG["missingness"]["warning_share"]
LOCAL_TZ = CONFIG["timezone"]                       # "Africa/Cairo": the calendar the daily dates belong to

PATHS = {k: ROOT / v for k, v in CONFIG["paths"].items()}
RAW, INTERIM, REJECTED, FINAL, REPORTS = (PATHS[k] for k in ("raw", "interim", "rejected", "final", "reports"))
LOG = ROOT / CONFIG["logging"]["file"]

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
VALUES = ["tmax_c", "tmin_c", "prcp_mm"]
