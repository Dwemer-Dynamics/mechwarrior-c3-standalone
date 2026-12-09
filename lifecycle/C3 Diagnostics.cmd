@echo off
setlocal
echo C3 - Standalone diagnostics
echo.
echo [1] Collect logs on the desktop
echo [2] Collect logs and saved Whisper transcripts on the desktop
echo [3] Enable transcript recording for the next MW5 launch
echo [4] Disable transcript recording for the next MW5 launch
echo [Q] Quit
choice /C 1234Q /N /M "Choose an option: "
if errorlevel 5 exit /b
if errorlevel 4 goto disable
if errorlevel 3 goto enable
if errorlevel 2 goto collect_text
if errorlevel 1 goto collect
exit /b

:collect
start "" /wait "%~dp0Speech\C3.Lifecycle.exe" diagnostics collect
goto collected

:collect_text
start "" /wait "%~dp0Speech\C3.Lifecycle.exe" diagnostics collect --include-transcripts
goto collected

:enable
start "" /wait "%~dp0Speech\C3.Lifecycle.exe" diagnostics enable
if errorlevel 1 goto failed
echo Transcript recording enabled. Restart MW5 to apply the change.
goto done

:disable
start "" /wait "%~dp0Speech\C3.Lifecycle.exe" diagnostics disable
if errorlevel 1 goto failed
echo Transcript recording disabled for the next MW5 launch. Previously saved text remains local.
goto done

:collected
if "%errorlevel%"=="3" goto no_logs
if errorlevel 1 goto failed
echo Created a C3-Diagnostics ZIP on your desktop. Review it before sharing.
goto done

:no_logs
echo No C3 logs yet. Play a mission, exit MW5, and try again.
goto done

:failed
echo C3 could not complete this action. Check the mod installation and try again with MW5 closed.

:done
pause
