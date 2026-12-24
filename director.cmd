@echo off
setlocal
rem Priority: H3_EDIT_PY, local binding, project venv, then PATH.
if not defined H3_EDIT_PY if exist "%~dp0.local\python.txt" set /p H3_EDIT_PY=<"%~dp0.local\python.txt"
if not defined H3_EDIT_PY if exist "%~dp0.venv\Scripts\python.exe" set "H3_EDIT_PY=%~dp0.venv\Scripts\python.exe"
if not defined H3_EDIT_PY for %%I in (python.exe) do set "H3_EDIT_PY=%%~$PATH:I"
if not exist "%H3_EDIT_PY%" (
  echo Set H3_EDIT_PY to a local Python executable with the required packages.
  exit /b 2
)
"%H3_EDIT_PY%" -B -X utf8 "%~dp0src\director.py" %*
exit /b %ERRORLEVEL%
