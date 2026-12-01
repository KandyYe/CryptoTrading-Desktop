@echo off
chcp 65001 >nul
rem Usage: build_windows.bat [nuitka] [extra ps1 args]
rem e.g. build_windows.bat nuitka -Console
setlocal
rem Save script dir first: SHIFT also shifts %0, which breaks %~dp0 later
set "SCRIPT_DIR=%~dp0"
set "TOOL=%~1"
if "%TOOL%"=="" set "TOOL=nuitka"
set "REST="
:loop
shift
if "%~1"=="" goto run
set "REST=%REST% %1"
goto loop
:run
powershell -NoProfile -ExecutionPolicy Bypass -File "%SCRIPT_DIR%build_windows.ps1" -Tool %TOOL% %REST%
set "RC=%ERRORLEVEL%"
echo.
pause
exit /b %RC%
