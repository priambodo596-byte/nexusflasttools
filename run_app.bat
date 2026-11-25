@echo off
REM One-click setup + launch for Nexus Flash Studio. Double-click from C:\flastools.
cd /d "%~dp0"

if not exist .venv\Scripts\python.exe (
    echo Creating virtual environment...
    py -3.11 -m venv .venv 2>nul || py -3 -m venv .venv
    if errorlevel 1 ( echo Python 3.11+ not found. Install it from python.org and retry. & pause & exit /b 1 )
)

call .venv\Scripts\activate.bat
echo Installing dependencies (first run only takes a minute)...
python -m pip install --quiet --upgrade pip
python -m pip install --quiet -r requirements.txt
if errorlevel 1 ( echo Dependency install failed. See the messages above. & pause & exit /b 1 )

echo Running tests...
python -m pytest -q
if errorlevel 1 ( echo Some tests failed. The app will still start. )

echo Starting Nexus Flash Studio...
python main.py
if errorlevel 1 (
    echo.
    echo The app exited with an error. Copy the text above, or send data\logs\crash.log / %%LOCALAPPDATA%%\NexusFlashStudio\logs\crash.log
    pause
)
