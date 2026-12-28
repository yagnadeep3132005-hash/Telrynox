@echo off
title Starting Telrynox

cd /d "%~dp0"

echo Starting Telrynox services...
docker compose up -d

echo.
echo Checking service status...
docker compose ps

echo.
echo Opening Telrynox API documentation...
timeout /t 3 >nul
start http://localhost:8000/docs

pause