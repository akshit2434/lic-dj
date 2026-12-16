@echo off
rem Double-click me on Windows.
title LICDJ
call "%~dp0dj.bat"
if errorlevel 1 (
  echo.
  echo LICDJ stopped with an error. The text above says why.
  pause
)
