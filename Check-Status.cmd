@echo off
setlocal
echo MMU Academic Agent - Health Check
echo.
call "%~dp0mmu.cmd" doctor
echo.
pause
