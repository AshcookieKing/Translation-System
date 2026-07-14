@echo off
cd /d "%~dp0"
set PYTHONPATH=%APPDATA%\Python\Python312\site-packages;%PYTHONPATH%
echo Building TranslationSystem (onedir — fixes numpy crash)...
"%APPDATA%\Python\Python312\Scripts\pyinstaller.exe" --noconfirm --clean ^
  --name TranslationSystem ^
  --windowed ^
  --onedir ^
  --hidden-import=uiautomation ^
  --hidden-import=pyaudiowpatch ^
  --hidden-import=faster_whisper ^
  --hidden-import=ctranslate2 ^
  --hidden-import=av ^
  --hidden-import=winocr ^
  --hidden-import=deep_translator ^
  --hidden-import=pynput.keyboard._win32 ^
  --hidden-import=pynput.mouse._win32 ^
  --hidden-import=numpy ^
  --copy-metadata=numpy ^
  --copy-metadata=faster_whisper ^
  main.py
if errorlevel 1 exit /b 1
echo Zipping...
powershell -NoProfile -Command "Compress-Archive -Path 'dist\TranslationSystem\*' -DestinationPath 'dist\TranslationSystem-windows.zip' -Force"
echo Done: dist\TranslationSystem-windows.zip
