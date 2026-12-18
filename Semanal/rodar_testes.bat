@echo off
setlocal
cd /d "%~dp0"
"%USERPROFILE%\venv\Scripts\python.exe" -m pytest tests -q %*
echo.
pause
endlocal
