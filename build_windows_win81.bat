@echo off
setlocal
python -c "import sys; assert sys.version_info[:2] == (3, 9), 'Use 64-bit Python 3.9 for the Windows 8.1 build.'"
if errorlevel 1 exit /b 1

python -m pip install --upgrade "pip<25.2"
if errorlevel 1 exit /b 1

python -m pip install -r requirements-win81-dev.txt
if errorlevel 1 exit /b 1

python -m compileall -q armaforge main.py tests
if errorlevel 1 exit /b 1

set QT_QPA_PLATFORM=offscreen
python -c "from armaforge.qt_compat import QT_BINDING; assert QT_BINDING == 'PySide2', QT_BINDING; from armaforge.ui import MainWindow; from PySide2.QtWidgets import QApplication; app=QApplication([]); window=MainWindow(); window.close(); print('PySide2 UI smoke test OK')"
if errorlevel 1 exit /b 1

python -m pytest -q
if errorlevel 1 exit /b 1

python -m PyInstaller --noconfirm --clean --onefile --windowed ^
  --name "GPT-Pipeline-Arma-Win81" ^
  --collect-all PySide2 ^
  --collect-all shiboken2 ^
  --hidden-import PySide2.QtCore ^
  --hidden-import PySide2.QtWidgets ^
  main.py
if errorlevel 1 (
  echo Windows 8.1 EXE build failed.
  exit /b 1
)

set QT_QPA_PLATFORM=offscreen
dist\GPT-Pipeline-Arma-Win81.exe --smoke-test
if errorlevel 1 (
  echo Windows 8.1 EXE smoke test failed.
  exit /b 1
)

echo Build output: dist\GPT-Pipeline-Arma-Win81.exe
echo Built with Python 3.9, PySide2 5.15.2.1 and Qt 5.15.2.
echo Blender and optional Arma tools must still be configured separately.
endlocal
