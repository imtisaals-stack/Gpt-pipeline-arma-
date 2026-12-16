@echo off
setlocal
python -m pip install --upgrade pip
if errorlevel 1 exit /b 1
python -m pip install -r requirements.txt pyinstaller
if errorlevel 1 exit /b 1
python -m PyInstaller --noconfirm --clean --windowed --name "GPT-Pipeline-Arma" main.py
if errorlevel 1 (
  echo Build failed.
  exit /b 1
)
echo Build output: dist\GPT-Pipeline-Arma
echo Blender must be installed separately and configured in the application.
endlocal
