@echo off
setlocal
set "ROOT=%~dp0"
set "BACKEND_PY=%ROOT%backend\.venv\Scripts\python.exe"
pushd "%ROOT%"

if /I "%~1"=="--help" goto :help

where py >nul 2>&1
if errorlevel 1 (
    echo ERROR: Python Launcher for Windows was not found.
    echo Install Python 3.10 or newer with the py launcher, then run this file again.
    goto :fail
)
py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)"
if errorlevel 1 (
    echo ERROR: Python 3.10 or newer is required.
    goto :fail
)

where node >nul 2>&1
if errorlevel 1 (
    echo ERROR: Node.js was not found. Install Node.js 20.19+ or 22.12+.
    goto :fail
)
node -e "const [major,minor]=process.versions.node.split('.').map(Number);const ok=(major===20&&minor>=19)||(major>=22&&(major>22||minor>=12));process.exit(ok?0:1)"
if errorlevel 1 (
    echo ERROR: Node.js 20.19+ or 22.12+ is required by the frontend build tools.
    goto :fail
)
where npm >nul 2>&1
if errorlevel 1 (
    echo ERROR: npm was not found. Install Node.js with npm included.
    goto :fail
)

if not exist "%BACKEND_PY%" (
    echo Creating backend virtual environment...
    py -3 -m venv "%ROOT%backend\.venv"
    if errorlevel 1 goto :fail
)

"%BACKEND_PY%" -c "import fastapi, uvicorn, solar_glare" >nul 2>&1
if errorlevel 1 (
    echo Installing backend dependencies into backend\.venv...
    "%BACKEND_PY%" -m pip install -e "backend[dev]"
    if errorlevel 1 goto :fail
)

if not exist "%ROOT%frontend\node_modules\.bin\vite.cmd" (
    echo Installing frontend dependencies with npm ci...
    pushd "%ROOT%frontend"
    call npm ci
    if errorlevel 1 (
        popd
        goto :fail
    )
    popd
)

if /I "%~1"=="--check" goto :check_only

echo Starting the API and frontend in separate command windows...
start "SolarGlareAnalysis Backend" /D "%ROOT%" cmd /k ""%BACKEND_PY%" -m uvicorn solar_glare.api:app --app-dir backend\src --host 127.0.0.1 --port 8000 --reload --reload-dir backend\src"
start "SolarGlareAnalysis Frontend" /D "%ROOT%frontend" cmd /k "npm run dev -- --host 127.0.0.1 --strictPort"

echo.
echo Frontend:  http://127.0.0.1:5173
echo API docs:  http://127.0.0.1:8000/docs
echo API health: http://127.0.0.1:8000/health
echo Close both service windows or press Ctrl+C in each to stop the services.
ping -n 4 127.0.0.1 >nul
start "" "http://127.0.0.1:5173"
popd
exit /b 0

:check_only
echo Dependency check passed. Run start-local.bat without --check to launch both services.
popd
exit /b 0

:help
echo Usage: start-local.bat [--check ^| --help]
echo.
echo Starts the local backend and frontend. Missing Python/npm dependencies are installed
echo into backend\.venv and frontend\node_modules on first use.
echo --check verifies prerequisites and dependencies without starting services.
popd
exit /b 0

:fail
echo.
echo Startup did not complete. Review the error above.
popd
pause
exit /b 1
