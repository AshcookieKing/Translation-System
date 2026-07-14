@echo off
cd /d "%~dp0"
set PYTHONPATH=%APPDATA%\Python\Python312\site-packages;%PYTHONPATH%
echo Building TranslationSystem.exe (onefile)...
"%APPDATA%\Python\Python312\Scripts\pyinstaller.exe" --noconfirm --clean ^
  --name TranslationSystem ^
  --windowed ^
  --onefile ^
  --noupx ^
  --collect-binaries numpy ^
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
echo Done: dist\TranslationSystem.exe
dir dist\TranslationSystem.exe
