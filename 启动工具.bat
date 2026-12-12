@echo off
rem Launch the local browser editor. Drop a standard ROM onto this file to open it.
setlocal DisableDelayedExpansion
set "GBA_TOOL_ROM=%~f1"
pushd "%~dp0" || exit /b 1
call :pick_python
if not defined GBA_PY (
    echo [ERROR] No Python 3.11+ was found. 1>&2
    echo         Install one, or set GBA_TOOL_PYTHON to a suitable python.exe. 1>&2
    popd
    pause
    exit /b 1
)
if defined GBA_TOOL_ROM (
    "%GBA_PY%" -B run.py web --rom "%GBA_TOOL_ROM%"
) else (
    "%GBA_PY%" -B run.py web --latest
)
set "GBA_TOOL_EXIT=%ERRORLEVEL%"
popd
if not "%GBA_TOOL_EXIT%"=="0" pause
exit /b %GBA_TOOL_EXIT%

:pick_python
set "GBA_PY="
if defined GBA_TOOL_PYTHON call :probe "%GBA_TOOL_PYTHON%"
if defined GBA_PY goto :eof
call :probe python
if defined GBA_PY goto :eof
call :probe py
if defined GBA_PY goto :eof
call :probe "C:\ProgramData\anaconda3\python.exe"
if defined GBA_PY goto :eof
for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python3*") do (
    if not defined GBA_PY call :probe "%%~fD\python.exe"
)
goto :eof

:probe
"%~1" -c "import sys;raise SystemExit(0 if sys.version_info>=(3,11) else 1)" >nul 2>&1
if not errorlevel 1 set "GBA_PY=%~1"
goto :eof
