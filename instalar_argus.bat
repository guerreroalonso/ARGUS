@echo off
setlocal
rem pushd (not cd): it also works from a network folder (\\server\...), to which it gives a drive letter.
pushd "%~dp0"
echo === ARGUS installation ===
where uv >nul 2>nul
if %errorlevel%==0 goto sync
if exist "%USERPROFILE%\.local\bin\uv.exe" goto addpath
echo.
echo uv (the Python manager) was not found. It is installed with its official installer:
echo   https://docs.astral.sh/uv/
powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://astral.sh/uv/install.ps1 | iex"
if errorlevel 1 goto fail
:addpath
set "PATH=%USERPROFILE%\.local\bin;%PATH%"
:sync
echo.
echo Downloading Python 3.12 and the libraries of ARGUS (PySide6, NumPy, Numba, pydicom, Matplotlib)...
echo The first time it takes a few minutes.
uv sync --extra dev
if errorlevel 1 goto fail
echo.
echo Done. To open ARGUS: double-click ARGUS.bat
echo (or drag a .in or .geo file onto ARGUS.bat).
pause
popd
exit /b 0
:fail
echo.
echo Something went wrong. Copy the message above.
pause
popd
exit /b 1
