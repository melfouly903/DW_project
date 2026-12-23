"""Logging: UTC time stamps (the trailing Z), INFO/WARNING/ERROR, written to logs/pipeline.log and the console."""
import logging, sys, time
from src.utils.settings import LOG

def logger():
    LOG.parent.mkdir(parents=True,exist_ok=True)
    logging.Formatter.converter = time.gmtime     # the "Z" suffix means UTC
    logging.basicConfig(level=logging.INFO, format="%(asctime)sZ %(levelname)s %(message)s",
                        handlers=[logging.FileHandler(LOG,mode="a",encoding="utf-8"),logging.StreamHandler(sys.stdout)],
                        force=True)
    return logging.getLogger("climate_pipeline")
