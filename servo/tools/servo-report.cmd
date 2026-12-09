@echo off
rem Read-only servo health check (writes nothing to the servos).
rem Uses a Python that has pyserial, even if a virtualenv without it is active.
setlocal
cd /d "%~dp0"
set "RUN="
for %%P in ("py -3") do (
    if not defined RUN (
        %%~P -c "import sys; sys.exit(0 if sys.prefix==sys.base_prefix else 3)" >nul 2>&1 && %%~P -c "import serial" >nul 2>&1 && set "RUN=%%~P"
    )
)
if not defined RUN (
    python -c "import sys; sys.exit(0 if sys.prefix==sys.base_prefix else 3)" >nul 2>&1 && python -c "import serial" >nul 2>&1 && set "RUN=python"
)
if not defined RUN (
    echo No Python here has pyserial. Install it:
    echo     python -m pip install -r "%~dp0..\servo-web\requirements.txt"
    pause
    exit /b 1
)
%RUN% "%~dp0..\servo-web\servo_report.py" %*
endlocal