@echo off
setlocal
chcp 65001 >nul
title Local Web Tool
cd /d "%~dp0"
if defined LOCAL_WEB_TOOL_PYTHON (
  set "PY=%LOCAL_WEB_TOOL_PYTHON%"
) else (
  set "PY=python"
)
"%PY%" -X utf8 "%~dp0app.py" --open %*
if errorlevel 1 pause
endlocal
