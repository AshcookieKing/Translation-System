@echo off
cd /d "%~dp0"
pip install --user -r requirements.txt pyinstaller -q
echo Building TranslationSystem.exe ...
python -m PyInstaller --noconfirm --clean ^
  --name TranslationSystem ^
  --windowed ^
  --onefile ^
  --hidden-import=uiautomation ^
  --hidden-import=pyaudiowpatch ^
  --hidden-import=faster_whisper ^
  --hidden-import=ctranslate2 ^
  --hidden-import=av ^
  --hidden-import=winocr ^
  --hidden-import=deep_translator ^
  --hidden-import=pynput.keyboard._win32 ^
  --hidden-import=pynput.mouse._win32 ^
  --collect-all=faster_whisper ^
  --collect-all=ctranslate2 ^
  main.py
echo.
echo Done: dist\TranslationSystem.exe
pause
