@echo off
REM ==========================================================================
REM 4_publicar_pages.bat - atualiza o dashboard do GitHub Pages
REM   Gera a copia estatica dos resultados (pasta pages) e envia para o
REM   GitHub (dashboard/pages). O site atualiza sozinho em 1-2 minutos.
REM   Precisa do token do GitHub no config.env (o 3_abrir_tunel.bat pede).
REM   Tambem roda sozinho todo dia as 14h, junto com a coleta de dados.
REM ==========================================================================
chcp 65001 >nul
cd /d "%~dp0"
node --env-file=config.env gerar_estaticos.js --publicar
pause
