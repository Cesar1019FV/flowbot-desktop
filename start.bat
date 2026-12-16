@echo off
setlocal EnableExtensions
cd /d "%~dp0"

echo ============================================
echo   FlowBot
echo ============================================
echo.

rem ---------------------------------------------------------------- prerequisites
echo Checking prerequisites...
echo.

rem Python (prefer the Windows launcher "py")
set "PY_CMD="
where py >nul 2>nul && set "PY_CMD=py -3"
if not defined PY_CMD (
    where python >nul 2>nul && set "PY_CMD=python"
)
if not defined PY_CMD goto :python_missing
%PY_CMD% --version >nul 2>nul
if errorlevel 1 goto :python_missing
for /f "delims=" %%v in ('%PY_CMD% --version 2^>^&1') do set "PYTHON_VERSION=%%v"
if defined PYTHON_VERSION (
    echo [1/5] Python found: %PYTHON_VERSION%
) else (
    echo [1/5] Python found.
)

rem Node + npm
where node >nul 2>nul
if errorlevel 1 goto :node_missing
where npm >nul 2>nul
if errorlevel 1 goto :node_missing
for /f "delims=" %%v in ('node --version') do set "NODE_VERSION=%%v"
if defined NODE_VERSION (
    echo [2/5] Node found: %NODE_VERSION% ^(npm included^)
) else (
    echo [2/5] Node found ^(npm included^)
)

rem ffmpeg + ffprobe
where ffmpeg >nul 2>nul
if errorlevel 1 goto :ffmpeg_missing
where ffprobe >nul 2>nul
if errorlevel 1 goto :ffmpeg_missing
echo [3/5] ffmpeg and ffprobe found.

rem ---------------------------------------------------------------- .env
if not exist ".env" (
    if exist ".env.example" (
        copy ".env.example" ".env" >nul
        echo [i] No habia .env: creado desde .env.example.
        echo     Rellena OPENAI_API_KEY para usar la IA.
        echo.
    )
)

rem ---------------------------------------------------------------- Python env
if not exist ".venv\Scripts\python.exe" (
    echo [4/5] Python environment not found. Creating .venv...
    py -3 -m venv .venv 2>nul || python -m venv .venv
    if errorlevel 1 goto :python_error
    ".venv\Scripts\python.exe" -m pip install --upgrade pip >nul
) else (
    echo [4/5] Python environment found.
)

".venv\Scripts\python.exe" -c "import importlib.util as u; raise SystemExit(0 if all(u.find_spec(m) for m in ('faster_whisper','openai','numpy','PIL')) else 1)" >nul 2>nul
if errorlevel 1 (
    echo [4/5] Python packages not installed. Installing...
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
    if errorlevel 1 goto :python_error
    echo [4/5] Python packages installed.
) else (
    echo [4/5] Python packages already installed.
)

rem ---------------------------------------------------------------- flow-mcp
for /f "delims=" %%D in ('".venv\Scripts\python.exe" -c "import sys;sys.path.insert(0,'src');import config;config.load_env();print(config.flow_mcp_dir())" 2^>nul') do set "FLOW_DIR=%%D"
if not defined FLOW_DIR set "FLOW_DIR=flow-mcp"

if not exist "%FLOW_DIR%\package.json" goto :flow_missing

if exist "%FLOW_DIR%\node_modules" (
    echo [5/5] flow-mcp packages already installed.
) else (
    echo [5/5] flow-mcp packages not installed. Installing...
    pushd "%FLOW_DIR%"
    call npm install
    if errorlevel 1 (
        popd
        goto :flow_build_error
    )
    popd
    echo [5/5] flow-mcp packages installed.
)

if exist "%FLOW_DIR%\dist\index.js" (
    echo [5/5] flow-mcp build already present.
) else (
    echo [5/5] flow-mcp not built. Building...
    pushd "%FLOW_DIR%"
    call npm run build
    if errorlevel 1 (
        popd
        goto :flow_build_error
    )
    popd
    echo [5/5] flow-mcp build ready.
)

if not exist "%USERPROFILE%\.flow-mcp\chrome-profile" (
    echo [5/5] Warning: flow-mcp has no Google session yet.
    echo        Run once:
    echo            cd "%FLOW_DIR%"
    echo            npm run login
    echo.
)

echo.
echo Starting FlowBot...
echo.
".venv\Scripts\python.exe" src\app.py %*
if errorlevel 1 pause
goto :eof

rem ---------------------------------------------------------------- errors
:python_missing
echo.
echo Python 3.10 or newer is required but was not found.
echo Install it from https://www.python.org/downloads/
echo and check "Add python.exe to PATH".
echo Then run start.bat again.
pause
goto :eof

:node_missing
echo.
echo Node.js 22 or newer is required but was not found.
echo npm comes with Node.js, so install Node.js LTS from https://nodejs.org/
echo and check "Add to PATH".
echo Then run start.bat again.
pause
goto :eof

:ffmpeg_missing
echo.
echo ffmpeg and ffprobe are required but were not found in PATH.
echo Install ffmpeg manually and add its "bin" folder to PATH, for example:
echo    C:\ffmpeg\bin
echo See GUIDE_INSTALLATION.md.
echo Then run start.bat again.
pause
goto :eof

:python_error
echo.
echo Python could not be prepared.
echo Check your internet connection and your Python installation.
echo If it keeps failing, delete the ".venv" folder and run start.bat again.
pause
goto :eof

:flow_missing
echo.
echo flow-mcp was not found at:
echo    %FLOW_DIR%
echo Fix FLOW_MCP_DIR in .env or place flow-mcp in the project root.
echo See GUIDE_INSTALLATION.md.
pause
goto :eof

:flow_build_error
echo.
echo flow-mcp packages/build failed.
echo Open a terminal in "%FLOW_DIR%" and run:
echo     npm install
echo     npm run build
pause
goto :eof
