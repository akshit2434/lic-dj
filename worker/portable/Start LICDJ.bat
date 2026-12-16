@echo off
title LICDJ
cd /d "%~dp0"
if not exist "python\python.exe" goto notextracted
if not exist "data\cues" goto notextracted
"python\python.exe" "app\run.py" --open
echo.
echo LICDJ stopped. If there is an error above, take a screenshot of it.
pause
exit /b

:notextracted
echo Please extract the whole zip first:
echo right-click the zip, choose "Extract All...", then open the new folder and run Start LICDJ again.
pause
