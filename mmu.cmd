@echo off
setlocal
set "MMU_SCRIPT=%~dp0scripts\agent.ps1"
where pwsh >nul 2>&1
if errorlevel 1 goto fallback
pwsh -NoProfile -ExecutionPolicy Bypass -File "%MMU_SCRIPT%" %*
exit /b %ERRORLEVEL%
:fallback
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%MMU_SCRIPT%" %*
exit /b %ERRORLEVEL%
