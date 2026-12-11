@echo off
rem Builds dist\Glitcher\Glitcher.exe. Double-click it, or run it from anywhere.
setlocal
cd /d "%~dp0\..\.."

set PY=py -3
%PY% --version >nul 2>&1 || set PY=python

if not exist .venv-build\Scripts\python.exe (
    %PY% -m venv .venv-build || goto :fail
)
.venv-build\Scripts\python -m pip install --upgrade pip || goto :fail
.venv-build\Scripts\python -m pip install . pyinstaller || goto :fail
.venv-build\Scripts\python packaging\windows\make_icon.py build\glitcher.ico || goto :fail
.venv-build\Scripts\python -m PyInstaller --noconfirm --clean packaging\windows\Glitcher.spec || goto :fail

echo.
echo Fatto: dist\Glitcher\Glitcher.exe
pause
exit /b 0

:fail
echo.
echo Build fallita, vedi i messaggi sopra.
pause
exit /b 1
