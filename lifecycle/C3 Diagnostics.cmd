@echo off
setlocal
title C3 Report
start "" /b /wait "%~dp0Speech\C3.Lifecycle.exe" diagnostics collect
if "%errorlevel%"=="0" exit /b 0
echo C3 could not save the report. Check that the mod is extracted and your Windows desktop folder is writable.
pause
exit /b 1
