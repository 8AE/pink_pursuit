@echo off
setlocal
pushd "%~dp0" || exit /b 1
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" pursuit.py play %*
) else (
    python pursuit.py play %*
)
set "result=%errorlevel%"
popd
if not "%result%"=="0" pause
exit /b %result%
