@echo off
rem LICDJ on Windows.  dj = start the player,  dj help = everything else.
setlocal
set "PATH=%PATH%;%USERPROFILE%\.local\bin"
set "PYTHONUTF8=1"
where uv >nul 2>nul || call :install || exit /b 1
if /i "%~1"=="help" goto help
set "EXTRA="
if /i "%~1"=="add" set "EXTRA=--extra ingest"
if /i "%~1"=="redo" set "EXTRA=--extra ingest"
rem Two commands on one line on purpose: "dj update" may replace this very file while it runs.
uv run --project "%~dp0." %EXTRA% python -m licdj %* & exit /b

:help
uv run --project "%~dp0." python -m licdj --help & exit /b

:install
echo First start: installing uv, which takes care of Python and everything else: https://docs.astral.sh/uv
powershell -NoProfile -ExecutionPolicy Bypass -Command "$env:UV_NO_MODIFY_PATH=1; irm https://astral.sh/uv/install.ps1 | iex"
where uv >nul 2>nul && exit /b 0
echo That didn't work. Are you online?
exit /b 1
