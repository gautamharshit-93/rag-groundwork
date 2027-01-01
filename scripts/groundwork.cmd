@echo off
rem Starts groundwork from cmd or PowerShell, where sh may be missing.
setlocal
set "GW_LIB=%~dp0..\lib"
where py >nul 2>nul
if not errorlevel 1 goto launcher
python -B "%GW_LIB%" %*
exit /b %errorlevel%
:launcher
py -3 -B "%GW_LIB%" %*
exit /b %errorlevel%
