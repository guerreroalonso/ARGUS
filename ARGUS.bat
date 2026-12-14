@echo off
rem Without changing folder (uv --project): a file with a relative path is found where it is given, and it also
rem works from a network folder, where cmd cannot enter with cd.
where uv >nul 2>nul
if errorlevel 1 set "PATH=%USERPROFILE%\.local\bin;%PATH%"
uv run --project "%~dp0." argus %*
if errorlevel 1 pause
