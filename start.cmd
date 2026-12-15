@echo off
setlocal EnableExtensions DisableDelayedExpansion
cd /d "%~dp0" || exit /b 1
set "PYTHONHOME="
set "PYTHONPATH="
set "VENV_PY=.venv\Scripts\python.exe"
set "CHECK_PY=import sys; sys.exit(sys.version_info < (3, 11))"
if exist "%VENV_PY%" goto check

py.exe -3 -c "%CHECK_PY%" >nul 2>&1
if not errorlevel 1 (
  py.exe -3 -m venv .venv
) else (
  python.exe -c "%CHECK_PY%" >nul 2>&1
  if errorlevel 1 goto missing
  python.exe -m venv .venv
)
if errorlevel 1 goto broken

:check
"%VENV_PY%" -c "%CHECK_PY%" >nul 2>&1
if errorlevel 1 goto broken
rem Recheck requirements even if an older launcher left a ready marker.
echo Checking PlanFilm packages. The first run may take a few minutes.
"%VENV_PY%" -m pip --require-virtualenv --disable-pip-version-check install -q -r requirements.txt
if errorlevel 1 goto failed
"%VENV_PY%" -c "import cv2, numpy, PIL"
if errorlevel 1 goto broken
if /i "%~1"=="--install-mcp" goto mcp
if /i "%~1"=="--avlu" goto avlu
"%VENV_PY%" -m planfilm studio --open
if not errorlevel 1 exit /b 0
echo PlanFilm Studio could not start. Check port 8848.
goto failed

:avlu
"%VENV_PY%" -m planfilm studio --workspace local/avlu-studio --port 8858 --open
if not errorlevel 1 exit /b 0
echo Avlu could not start. Check port 8858.
goto failed

:mcp
echo Installing the optional local MCP bridge.
"%VENV_PY%" -m pip --require-virtualenv --disable-pip-version-check install -q -r requirements-mcp.txt
if errorlevel 1 goto failed
"%VENV_PY%" -c "from mcp.server.fastmcp import FastMCP"
if errorlevel 1 goto failed
echo MCP ready. Open Studio with start.cmd.
exit /b 0

:missing
echo Install Python 3.11 or newer with the py launcher or add python.exe to PATH.
goto failed
:broken
echo Check Python 3.11 or newer and the project .venv. Rename a broken .venv and retry.
:failed
pause
exit /b 1
