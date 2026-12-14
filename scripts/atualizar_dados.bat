@echo off
REM ==========================================================================
REM atualizar_dados.bat - confere a ANAC e, se tiver novidade, roda:
REM    baixar -> limpar_dados -> carregar_mysql -> analisar_dados -> reinicia o dashboard
REM   O Agendador do Windows chama este arquivo todo dia (ver agendar_atualizacao.bat).
REM   À mão:  atualizar_dados.bat --so-verificar   (só mostra o que mudou)
REM           atualizar_dados.bat --forcar         (roda tudo mesmo sem novidade)
REM   Log de cada vez: dados\automacao\
REM ==========================================================================
chcp 65001 >nul
cd /d "%~dp0"
set PY=.venv\Scripts\python.exe
if not exist %PY% set PY=..\.venv\Scripts\python.exe
if not exist %PY% (echo Nao achei a .venv & exit /b 1)
%PY% atualizar_dados.py %*
