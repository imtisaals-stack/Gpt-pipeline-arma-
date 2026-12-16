@echo off
setlocal
python -m pip install --upgrade pip
if errorlevel 1 exit /b 1

python -m pip install -r requirements.txt pyinstaller
if errorlevel 1 exit /b 1

python -m PyInstaller --noconfirm --clean --onefile --windowed ^
  --name "GPT-Pipeline-Arma" ^
  --collect-all PySide6 ^
  --collect-all shiboken6 ^
  --collect-all numpy ^
  --hidden-import PySide6.QtCore ^
  --hidden-import PySide6.QtWidgets ^
  main.py
if errorlevel 1 (
  echo Build failed.
  exit /b 1
)

set QT_QPA_PLATFORM=offscreen
dist\GPT-Pipeline-Arma.exe --smoke-test
if errorlevel 1 (
  echo EXE smoke test failed.
  exit /b 1
)

echo Build output: dist\GPT-Pipeline-Arma.exe
echo Blender and the optional Arma 3 Object Builder add-on ZIP must be configured separately.
endlocal
