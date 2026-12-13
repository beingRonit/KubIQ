@echo off
setlocal EnableExtensions EnableDelayedExpansion
title KubIQ launcher

REM =====================================================================
REM  KubIQ - one-click launcher
REM
REM  1. Validates the project layout and the project virtual environment
REM  2. Checks that the email-processing + financial-analytics pipeline loads
REM  3. Confirms the backend port is free
REM  4. Starts the Vite frontend in NORMAL API MODE
REM  5. Generates a cryptographically random local admin token
REM  6. Starts the canonical FastAPI backend with that token
REM  7. Waits for /health, then prints the token to paste into sign-in
REM
REM  The pipeline is not a separate server: it runs inside the
REM  backend process, so step 2 only proves the models and modules load
REM  before the backend starts serving.
REM
REM  Token model:
REM    * The token printed at the end is KUBIQ_ADMIN_TOKEN for this run.
REM      It is regenerated every launch and never written to disk.
REM    * Paste it into KubIQ's sign-in screen. The backend exchanges it
REM      through POST /api/v1/auth/login for a time-limited "fws_" session
REM      token, which the frontend stores by itself. Nobody pastes that.
REM    * The frontend is started BEFORE the token exists, so the dev
REM      server process never inherits it. Only VITE_KUBIQ_API_URL and
REM      VITE_KUBIQ_DEMO_MODE reach Vite.
REM
REM  Mode: NORMAL API MODE only. Preview Mode (synthetic data) is
REM  explicitly switched off here, overriding any VITE_KUBIQ_* value in
REM  frontend\.env or .env.local.
REM
REM  Usage:
REM    start-kubiq.bat                start everything and open the browser
REM    start-kubiq.bat --no-browser   start everything, do not open a browser
REM =====================================================================

set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"
set "BACKEND_PORT=8000"
set "FRONTEND_PORT=5173"
set "PROFILE_TOKENS={}"

REM Interpreter selection: always use the project virtual environment. A global
REM Python on PATH may miss the project packages, so it is never a silent
REM fallback. Paths stay quoted so a project path with spaces works.
set "PYTHON=%ROOT%\.venv\Scripts\python.exe"

REM ---------------- execution mode ----------------
REM Normal API mode: live backend, no synthetic data. Vite gives an already-set
REM process environment variable precedence over .env / .env.local, so these
REM values win over whatever the frontend env files contain.
set "VITE_KUBIQ_DEMO_MODE=false"
set "VITE_KUBIQ_API_URL=http://127.0.0.1:%BACKEND_PORT%"
set "APP_MODE=normal API mode (live backend, Preview Mode off)"

set "OPEN_BROWSER=1"
if /i "%~1"=="--no-browser" set "OPEN_BROWSER=0"

REM No admin token may exist until step 5. Clear anything inherited from the
REM surrounding shell so no child process started below can pick it up.
set "ADMIN_TOKEN="
set "KUBIQ_ADMIN_TOKEN="
set "KUBIQ_PROFILE_TOKENS="

echo ============================================================
echo   KubIQ launcher
echo   project : %ROOT%
echo   backend : http://127.0.0.1:%BACKEND_PORT%
echo   frontend: http://127.0.0.1:%FRONTEND_PORT%
echo   mode    : %APP_MODE%
echo ============================================================
echo.

REM ---------------- 1. project paths + Python ----------------
echo [1/6] Checking project layout and Python...
if not exist "%ROOT%\backend\app\main.py" goto :fail_root
if not exist "%ROOT%\frontend\package.json" goto :fail_frontend_dir
if not exist "%PYTHON%" goto :fail_venv
"%PYTHON%" --version >NUL 2>&1
if errorlevel 1 goto :fail_venv
echo       interpreter: %PYTHON%
"%PYTHON%" --version
echo.

REM ---------------- 2. Pipeline readiness ----------------
echo [2/6] Checking email-processing and financial-analytics pipeline...
pushd "%ROOT%"
if errorlevel 1 goto :fail_root
set "PYTHONPATH=%ROOT%"
REM Placeholder values only for the import probe; cleared again immediately.
set "KUBIQ_ADMIN_TOKEN=pipeline-readiness-probe"
set "KUBIQ_PROFILE_TOKENS=%PROFILE_TOKENS%"
"%PYTHON%" -c "from pipeline.email_processing.src.models.classify import classify_email; from pipeline.email_processing.src.extract.fields import extract_fields; from backend.app.email_processing_adapter import process_raw_email; import backend.app.financial_analytics_service; print('      pipeline OK - email-processing classifier/extractor and financial analytics loaded')"
if errorlevel 1 goto :fail_pipeline
popd
set "KUBIQ_ADMIN_TOKEN="
set "KUBIQ_PROFILE_TOKENS="
if defined KUBIQ_ADMIN_TOKEN goto :fail_env
echo.

REM ---------------- 3. Ports ----------------
echo [3/6] Checking ports...
call :port_busy %BACKEND_PORT%
if "!_busy!"=="1" goto :fail_port_busy
echo       port %BACKEND_PORT% is free
call :port_busy %FRONTEND_PORT%
if "!_busy!"=="1" (set "_fe_reuse=1" & echo       port %FRONTEND_PORT% already in use - reusing it, not starting a second dev server) else (set "_fe_reuse=0")
echo.

REM ---------------- 4. Frontend (started before any token exists) ----------------
echo [4/6] Starting frontend in %APP_MODE%...
if "!_fe_reuse!"=="1" (
    call :check_frontend_mode
) else (
    start "KubIQ Frontend" /D "%ROOT%\frontend" cmd /k npm run dev
)
call :wait_http "http://127.0.0.1:%FRONTEND_PORT%/" 90
if errorlevel 1 goto :fail_frontend
echo       frontend answering on http://127.0.0.1:%FRONTEND_PORT%
echo.

REM ---------------- 5. Random admin token ----------------
echo [5/6] Generating a random local admin token...
set "ADMIN_TOKEN="
for /f "usebackq delims=" %%T in (`powershell.exe -NoProfile -NonInteractive -Command "$b=New-Object byte[] 32;[System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($b);$s=[Convert]::ToBase64String($b).TrimEnd('=').Replace('+','-').Replace('/','_');if($s.Length -eq 43){$s}"`) do set "ADMIN_TOKEN=%%T"
if not defined ADMIN_TOKEN goto :fail_token
call :valid_token "%ADMIN_TOKEN%"
if errorlevel 1 goto :fail_token
echo       token generated: 32 random bytes, 43 url-safe characters
echo.

REM ---------------- 6. Backend (only process that gets the token) ----------------
echo [6/6] Starting backend (pipeline runs inside this process)...
set "KUBIQ_ADMIN_TOKEN=%ADMIN_TOKEN%"
set "KUBIQ_PROFILE_TOKENS=%PROFILE_TOKENS%"
start "KubIQ Backend" /D "%ROOT%" cmd /k ""%PYTHON%" -m uvicorn backend.app.main:app --host 127.0.0.1 --port %BACKEND_PORT%"
call :wait_http "http://127.0.0.1:%BACKEND_PORT%/health" 90
if errorlevel 1 goto :fail_backend
echo       backend answering on http://127.0.0.1:%BACKEND_PORT%
echo.

if "%OPEN_BROWSER%"=="1" start "" "http://127.0.0.1:%FRONTEND_PORT%/"

echo ============================================================
echo   KubIQ is running
echo.
echo   Frontend : http://127.0.0.1:%FRONTEND_PORT%
echo   API      : http://127.0.0.1:%BACKEND_PORT%
echo   API docs : http://127.0.0.1:%BACKEND_PORT%/docs
echo.
echo   LOCAL LOGIN TOKEN - paste into KubIQ sign-in
echo   Copy this token and paste it into KubIQ's sign-in screen:
echo.
echo   %ADMIN_TOKEN%
echo.
echo   Access : Local administrator
echo ============================================================
echo.
echo   Each service runs in its own window. Close those two windows
echo   to stop them, or press Ctrl+C inside each one.
echo   The token is valid until this launcher's backend stops; rerun
echo   this file to get a new one.
echo.
exit /b 0

REM ===================== subroutines =====================
:port_busy
REM %1 = port. Sets _busy=1 when something is already LISTENING on it.
set "_busy=0"
for /f "tokens=*" %%L in ('netstat -ano ^| findstr /r /c:":%1 .*LISTENING"') do set "_busy=1"
exit /b 0

:valid_token
REM %1 = token. Returns 0 only for exactly 43 URL-safe base64 characters.
REM The pipe must not have a space before it: cmd would echo it as part of the
REM value, and the forbidden-character test below would then reject every token.
set "_tok=%~1"
if not "!_tok:~43!"=="" exit /b 1
if "!_tok:~42,1!"=="" exit /b 1
echo(!_tok!|findstr /r /c:"[^A-Za-z0-9_-]" >NUL
if not errorlevel 1 exit /b 1
exit /b 0

:check_frontend_mode
REM Warn when the frontend already on the port is a Preview Mode dev server.
curl -s "http://127.0.0.1:%FRONTEND_PORT%/src/config/demoMode.js" 2>NUL | findstr /c:"DEMO_MODE = true" >NUL
if not errorlevel 1 (
    echo.
    echo       WARNING: the frontend on port %FRONTEND_PORT% is running Preview Mode.
    echo       Close that "KubIQ Frontend" window and run this launcher again
    echo       to get normal API mode.
    echo.
) else (
    echo       existing frontend is in normal API mode
)
exit /b 0

:wait_http
REM %1 = url, %2 = seconds to wait. Returns non-zero on timeout.
set "_n=%2"
:wait_loop
curl -s -f -o NUL "%1" >NUL 2>&1
if not errorlevel 1 exit /b 0
ping -n 2 127.0.0.1 >NUL
set /a _n-=1
if %_n% gtr 0 goto wait_loop
exit /b 1

REM ===================== failures =====================
:fail_root
echo.
echo ERROR: cannot find "%ROOT%\backend\app\main.py".
echo Keep start-kubiq.bat in the project root, next to backend\.
pause
exit /b 1

:fail_frontend_dir
echo.
echo ERROR: cannot find "%ROOT%\frontend\package.json".
echo Keep start-kubiq.bat in the project root, next to frontend\.
pause
exit /b 1

:fail_venv
echo.
echo ERROR: the project virtual environment was not found or cannot run.
echo Expected interpreter: "%PYTHON%"
echo.
echo Nothing was started. Create the environment once, then install the requirements, and run this launcher again:
echo     cd /d "%ROOT%"
echo     py -3 -m venv .venv
echo     ".venv\Scripts\python.exe" -m pip install -r requirements.txt
pause
exit /b 1

:fail_pipeline
popd
echo.
echo ERROR: the email-processing and financial-analytics pipeline failed to load.
echo Check that Python and the project requirements are installed, then run:
echo     cd /d "%ROOT%"
echo     ".venv\Scripts\python.exe" -m pip install -r requirements.txt
echo     ".venv\Scripts\python.exe" -c "from pipeline.email_processing.src.models.classify import classify_email"
pause
exit /b 1

:fail_env
echo.
echo ERROR: could not clear KUBIQ_ADMIN_TOKEN from the launcher environment.
echo Close this window and start the launcher from a fresh terminal.
pause
exit /b 1

:fail_port_busy
echo.
echo ERROR: port %BACKEND_PORT% is already in use.
echo A backend is already running there, and this launcher will not reuse it:
echo the new random token would not match that backend's admin token, so
echo sign-in would fail with a confusing error.
echo.
echo Nothing was started and no login token was generated.
echo.
echo Stop the existing KubIQ backend first:
echo   * close the old "KubIQ Backend" window, or
echo   * end whatever process is listening on port %BACKEND_PORT%
echo     (netstat -ano ^| findstr /r /c:":%BACKEND_PORT% .*LISTENING")
echo then run this launcher again.
pause
exit /b 1

:fail_token
echo.
echo ERROR: could not generate a valid random admin token with PowerShell.
echo No usable token was created and the backend was not started.
echo This launcher will never fall back to a fixed token.
echo.
echo Check that this works in a normal prompt:
echo     powershell.exe -NoProfile -NonInteractive -Command "echo ok"
pause
exit /b 1

:fail_backend
echo.
echo ERROR: the backend did not answer on http://127.0.0.1:%BACKEND_PORT%/health.
echo Look at the "KubIQ Backend" window for the first error it printed.
echo The token for this run was not printed and is no longer useful;
echo rerun this launcher to generate a fresh one.
pause
exit /b 1

:fail_frontend
echo.
echo ERROR: the frontend did not answer on http://127.0.0.1:%FRONTEND_PORT%/.
echo Look at the "KubIQ Frontend" window for the first error it printed.
pause
exit /b 1
