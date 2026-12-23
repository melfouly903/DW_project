@echo off
cd /d "%~dp0"
echo Rebuilding the offline data pipeline from saved raw snapshots...
python -m src.pipeline
if errorlevel 1 (
  echo Pipeline failed. Review logs\pipeline.log and the console output.
  pause
  exit /b 1
)
echo Starting the Streamlit dashboard...
python -m streamlit run app.py
