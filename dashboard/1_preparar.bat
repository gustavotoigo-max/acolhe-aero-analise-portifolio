@echo off
REM ==========================================================================
REM 1_preparar.bat - rodar UMA vez (ou de novo se apagar a pasta node_modules)
REM   a) confere se o Node.js esta instalado
REM   b) baixa as bibliotecas (express, mysql2, chart.js) para node_modules
REM   c) cria no MySQL o usuario "dashboard_leitura" (so leitura)
REM ==========================================================================
chcp 65001 >nul
cd /d "%~dp0"
where node >nul 2>nul || (echo Node.js nao encontrado. Instale a versao LTS em https://nodejs.org e rode de novo. & pause & exit /b 1)
echo Node.js encontrado:
node -v
echo.
echo Baixando as bibliotecas (1 a 2 minutos na primeira vez)...
call npm install --no-fund --no-audit || (echo Falhou o npm install. & pause & exit /b 1)
echo.
echo Criando o usuario so de leitura no MySQL...
call npm run criar-usuario
echo.
pause
