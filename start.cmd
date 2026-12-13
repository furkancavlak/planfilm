@echo off
setlocal
cd /d "%~dp0"
if not defined PLANFILM_BLENDER for /d %%D in ("..\..\_araclar\blender-*-windows-x64") do if exist "%%~fD\blender.exe" set "PLANFILM_BLENDER=%%~fD\blender.exe"
if not exist .venv\Scripts\python.exe (
  py -3 -c "import cv2,numpy,PIL" >nul 2>&1
  if not errorlevel 1 goto system
  py -3 -m venv .venv
  if errorlevel 1 goto failed
)
if not exist .venv\planfilm-ready (
  .venv\Scripts\python.exe -m pip install -r requirements.txt
  if errorlevel 1 goto failed
  type nul > .venv\planfilm-ready
)
.venv\Scripts\python.exe -m planfilm studio --open
if errorlevel 1 goto failed
exit /b 0
:system
py -3 -m planfilm studio --open
if not errorlevel 1 exit /b 0
:failed
echo PlanFilm could not start. Check Python, requirements and port 8848.
pause
exit /b 1
