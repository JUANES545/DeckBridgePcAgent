@echo off
REM Build a single-file Windows agent (requires Python 3.12+ on PATH as py -3.12).
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  py -3.12 -m venv .venv
  if errorlevel 1 (
    echo Install Python 3.12 from https://www.python.org/ or: winget install Python.Python.3.12
    exit /b 1
  )
)
call .venv\Scripts\activate.bat
python -m pip install -q --upgrade pip
pip install -q -r requirements.txt pyinstaller
pyinstaller --onefile --console --name DeckBridgePcAgent --clean --hidden-import=pairing_manager --hidden-import=agent_ux --hidden-import=session_file_log server.py
if errorlevel 1 exit /b 1
copy /Y "dist\DeckBridgePcAgent.exe" "DeckBridgePcAgent.exe"
echo.
echo OK: DeckBridgePcAgent.exe ^(run this or use Desktop shortcut^)
