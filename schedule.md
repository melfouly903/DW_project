# Schedule

The normal `python -m src.pipeline` command is offline and performs no source refresh. Run it weekly or after a reviewed source-data update.

**Windows Task Scheduler:** Program `C:\Path\To\Python\python.exe`; arguments `-m src.pipeline`; Start in the extracted project directory. Enable “run whether user is logged on or not” only if the account has directory permissions.

**Linux cron (weekly Sunday 02:00):**
```cron
0 2 * * 0 cd /path/to/egyptian_cities_climate_history_FINAL && /path/to/venv/bin/python -m src.pipeline >> logs/scheduled.log 2>&1
```

Review `logs/pipeline.log` after each run. A non-zero exit indicates an ERROR-severity validation failure. Retry only after inspecting the error; offline pipeline retries are local reruns, not API retries. Optional live ingestion refreshes remain separate commands and should be run deliberately, then reviewed and re-manifested before an offline publication run.
