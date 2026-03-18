@echo off
:: ════════════════════════════════════════════════════════════════════
::  SemiAI — Start Script (Windows)
::  Usage:  start.bat
:: ════════════════════════════════════════════════════════════════════

title SemiAI — Semiconductor Test Intelligence Platform

echo.
echo   ███████╗███████╗███╗   ███╗██╗ █████╗ ██╗
echo   ╚════██║╚════██╗████╗ ████║██║██╔══██╗██║
echo    ███████╗ ███╔═╝██╔████╔██║██║███████║██║
echo    ╚════██║███╔═╝ ██║╚██╔╝██║██║██╔══██║██║
echo   ███████║███████╗██║ ╚═╝ ██║██║██║  ██║██║
echo   ╚══════╝╚══════╝╚═╝     ╚═╝╚═╝╚═╝  ╚═╝╚═╝
echo.
echo   Semiconductor Test Intelligence Platform
echo.

:: Check .env
if not exist .env (
    echo [WARN] .env not found — copying from .env.example
    copy .env.example .env
    echo [OK] .env created.
)

:: Install deps
echo [INFO] Installing Python dependencies...
pip install -r requirements.txt -q

:: Start MCP Server
echo [INFO] Starting MCP Server on port 8090...
start "SemiAI MCP Server" /min python mcp_server\server.py --http
timeout /t 3 /nobreak >nul

:: Start API Gateway
echo [INFO] Starting API Gateway on port 8080...
start "SemiAI API Gateway" /min python agent\api_gateway.py
timeout /t 3 /nobreak >nul

:: Open browser
echo [INFO] Opening dashboard...
start http://localhost:8080

echo.
echo ============================================
echo   SemiAI is running!
echo ============================================
echo.
echo   Dashboard  -^>  http://localhost:8080
echo   MCP Server -^>  http://localhost:8090
echo   API Docs   -^>  http://localhost:8080/docs
echo.
echo   Close this window to stop all services.
echo.
pause
