@echo off
rem Ultima V Save Editor - Windows launcher.
rem Needs Python 3.9+ from https://www.python.org/ ; installs PySide6 on first run.
setlocal
cd /d "%~dp0"
set "PY="
where py >nul 2>&1 && set "PY=py -3" && set "PYW=pyw -3"
if not defined PY where python >nul 2>&1 && set "PY=python" && set "PYW=pythonw"
if not defined PY goto nopython
%PY% -c "import PySide6" >nul 2>&1
if not errorlevel 1 goto run
echo Installing PySide6, the Qt toolkit used by the editor. This happens only once...
%PY% -m pip install --user PySide6
if errorlevel 1 goto nopyside
:run
start "" %PYW% "%~dp0u5editor.py" %*
exit /b 0
:nopython
echo Python 3 was not found. Install it from https://www.python.org/downloads/
echo and tick "Add python.exe to PATH" during setup, then run this file again.
pause
exit /b 1
:nopyside
echo Could not install PySide6. Try running:  %PY% -m pip install PySide6
pause
exit /b 1
