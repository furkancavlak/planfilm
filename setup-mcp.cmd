@echo off
setlocal EnableExtensions DisableDelayedExpansion
cd /d "%~dp0" || exit /b 1
call "%~dp0start.cmd" --install-mcp %*
exit /b %errorlevel%
