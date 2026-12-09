@echo off
rem Start the servo bench web UI, using a Python that actually has the deps.
rem
rem Why this exists: VS Code / the terminal may have a virtualenv activated
rem (microduck_rl\.venv, for instance) and that env does not have starlette /
rem uvicorn, so "python server.py" fails with ModuleNotFoundError: uvicorn.
rem This script tries the candidates and runs the first one that works.
rem
rem   start-servo-web.cmd --port COM5      Windows URT-2
rem   start-servo-web.cmd --port /dev/ttyS2  板端（先停 robotd）
rem   start-servo-web.cmd --fake          不接硬件，模拟模式
rem   start-servo-web.cmd --http-port 8081 change the web port

setlocal
cd /d "%~dp0"

set "RUN="
for %%P in ("py -3") do (
    if not defined RUN (
        %%~P -c "import sys; sys.exit(0 if sys.prefix==sys.base_prefix else 3)" >nul 2>&1 && %%~P -c "import uvicorn, starlette, serial" >nul 2>&1 && set "RUN=%%~P"
    )
)
if not defined RUN (
    python -c "import sys; sys.exit(0 if sys.prefix==sys.base_prefix else 3)" >nul 2>&1 && python -c "import uvicorn, starlette, serial" >nul 2>&1 && set "RUN=python"
)

if not defined RUN (
    echo.
    echo No Python on this machine has the servo-tools dependencies.
    echo Install them into the Python you want to use:
    echo.
    echo     python -m pip install -r "%~dp0..\servo-web\requirements.txt"
    echo.
    echo If a virtualenv is active and it has no pip ^(uv-made envs often do not^),
    echo deactivate it first, or use uv:
    echo.
    echo     uv pip install --python ^<that-env^>\Scripts\python.exe -r "%~dp0requirements.txt"
    echo.
    pause
    exit /b 1
)

echo Using: %RUN%
echo.
%RUN% "%~dp0..\servo-web\server.py" %*
endlocal