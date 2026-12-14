@echo off
REM ==========================================================================
REM 2_iniciar_dashboard.bat - liga a API + dashboard em http://localhost:3000
REM   Deixe esta janela aberta enquanto usa o dashboard. Fechar = desligar.
REM ==========================================================================
chcp 65001 >nul
cd /d "%~dp0"
if not exist node_modules (echo Rode primeiro o 1_preparar.bat & pause & exit /b 1)
start "" /min cmd /c "timeout /t 3 >nul & start http://localhost:3000"
call npm start
pause
