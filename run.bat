@echo off
cd /d "%~dp0"
echo === Discord Translate Overlay ===
echo.
pip install --user -r requirements.txt -q
echo Starting...
python -u main.py
echo.
if exist crash.log (
  echo --- crash.log ---
  type crash.log
)
echo.
pause
