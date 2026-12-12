@echo off
setlocal
title C3 Report
if not exist "%~dp0Speech\C3.Lifecycle.exe" (
    echo The voice session host is missing. Check the Speech folder in the extracted C3 mod.
    pause
    exit /b 1
)
start "" /b /wait "%~dp0Speech\C3.Lifecycle.exe" diagnostics collect --show
if "%errorlevel%"=="0" exit /b 0
echo C3 could not save the report. Check that the mod is extracted and your Windows desktop folder is writable.
pause
exit /b 1
