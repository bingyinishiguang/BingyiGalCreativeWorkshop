@echo off
setlocal
cd /d "%~dp0"
set "PY_EXE="
set "PY_ARGS="
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -c "import PySide6" >nul 2>nul
  if not errorlevel 1 set "PY_EXE=%~dp0.venv\Scripts\python.exe"
)
rem The system py / python must really have PySide6.
if not defined PY_EXE (
  py -3 -c "import PySide6" >nul 2>nul
  if not errorlevel 1 (
    set "PY_EXE=py"
    set "PY_ARGS=-3"
  )
)
if not defined PY_EXE (
  python -c "import PySide6" >nul 2>nul
  if not errorlevel 1 set "PY_EXE=python"
)
rem When PATH has none of them, look in the default install locations.
if not defined PY_EXE (
  if exist "%LOCALAPPDATA%\Programs\Python\Python313\python.exe" set "PY_EXE=%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
)
if not defined PY_EXE (
  if exist "%LOCALAPPDATA%\Programs\Python\Launcher\py.exe" (
    set "PY_EXE=%LOCALAPPDATA%\Programs\Python\Launcher\py.exe"
    set "PY_ARGS=-3"
  )
)
if not defined PY_EXE (
  echo Python 3 with PySide6 was not found. Run: py -3 -m pip install PySide6
  pause
  exit /b 1
)
"%PY_EXE%" %PY_ARGS% desktop_pet.py %* > pet-debug.log 2>&1
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" (
  echo Companion startup failed. See pet-debug.log.
  type pet-debug.log
  pause
)
exit /b %RC%
