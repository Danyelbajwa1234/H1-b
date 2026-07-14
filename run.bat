@echo off
REM Quick launcher for FLAG ETA-9035 autofill
cd /d "%~dp0"
".venv\Scripts\python.exe" -m flag_autofill run %*
