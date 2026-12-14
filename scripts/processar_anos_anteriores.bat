@echo off
REM ==========================================================================
REM processar_anos_anteriores.bat - para 2024 e 2023, roda:
REM    limpar_dados -> carregar_mysql -> analisar_dados
REM   Cada ano vira um banco proprio (anac_projeto_2024, anac_projeto_2023).
REM   O 2025 (banco anac_projeto) NAO e tocado.
REM   Rode DEPOIS do baixar_anos_anteriores.bat. ~5 a 10 min por ano.
REM ==========================================================================
chcp 65001 >nul
cd /d "%~dp0"
set PY=.venv\Scripts\python.exe
if not exist %PY% (echo Nao achei a .venv & pause & exit /b 1)
for %%A in (2024 2023) do (
  echo.
  echo ===================== ANO %%A =====================
  %PY% limpar_dados.py %%A   || (echo [erro] limpar_dados %%A & pause & exit /b 1)
  %PY% carregar_mysql.py %%A || (echo [erro] carregar_mysql %%A & pause & exit /b 1)
  %PY% analisar_dados.py %%A || (echo [erro] analisar_dados %%A & pause & exit /b 1)
)
echo.
echo Pronto. Reinicie o dashboard (feche a janela dele e abra 2_iniciar_dashboard.bat).
pause
