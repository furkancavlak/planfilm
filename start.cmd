@echo off
rem PlanFilm for Windows: double-click to install and open Studio in this window.
rem Thin wrapper: finds Python 3.11+ and runs install.py --ask --foreground.
setlocal EnableExtensions DisableDelayedExpansion
cd /d "%~dp0" || exit /b 1
set "PYTHONHOME="
set "PYTHONPATH="
set "CHECK_PY=import sys; sys.exit(sys.version_info < (3, 11))"
rem The first argument may be one launcher switch; every other argument goes to install.py.
set "MODE=--ask --foreground"
if /i "%~1"=="--avlu" (
  set "MODE=--ask --foreground --workspace local/avlu-studio --port 8858"
  shift
) else if /i "%~1"=="--install-mcp" (
  set "MODE=--mcp --no-start"
  shift
)
set "EXTRA="
:collect
if "%~1"=="" goto collected
set EXTRA=%EXTRA% %1
shift
goto collect
:collected

py.exe -3 -c "%CHECK_PY%" >nul 2>&1
if not errorlevel 1 (
  py.exe -3 install.py %MODE%%EXTRA%
  goto done
)
python.exe -c "%CHECK_PY%" >nul 2>&1
if not errorlevel 1 (
  python.exe install.py %MODE%%EXTRA%
  goto done
)

echo PlanFilm icin Python 3.11 veya daha yenisi gerekli; bu bilgisayarda bulunamadi.
where winget.exe >nul 2>&1
if errorlevel 1 goto link
set "ANSWER="
set /p "ANSWER=Python 3.12 simdi winget ile kurulsun mu? [E/H] "
if /i not "%ANSWER%"=="E" if /i not "%ANSWER%"=="evet" goto link
winget.exe install -e --id Python.Python.3.12 --scope user
if errorlevel 1 goto link
echo Python kuruldu. Bu pencereyi kapatip start.cmd dosyasini yeniden calistir.
pause
exit /b 1

:link
echo Python 3.12'yi https://www.python.org/downloads/windows/ adresinden indirip kur,
echo kurulumda "Add python.exe to PATH" kutusunu isaretle, sonra start.cmd dosyasini yeniden calistir.
pause
exit /b 1

:done
set "RC=%errorlevel%"
if "%RC%"=="0" exit /b 0
echo.
echo PlanFilm tamamlanamadi (cikis kodu %RC%). Yukaridaki [planfilm] satirlarina bak.
pause
exit /b %RC%
