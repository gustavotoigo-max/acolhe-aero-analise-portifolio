@echo off
REM ==========================================================================
REM baixar_anos_anteriores.bat - baixa 2024 e 2023 (VRA, microdados, tarifas,
REM consumidor.gov) para as pastas dados\brutos\...\2024 e ...\2023.
REM   NAO mexe em nada de 2025. Arquivos que ja existem sao pulados, entao
REM   pode rodar de novo se cair no meio.
REM   Tempo: uns 15-30 min por ano (depende da internet). ~3 GB por ano.
REM ==========================================================================
chcp 65001 >nul
cd /d "%~dp0"
set PY=.venv\Scripts\python.exe
if not exist %PY% (echo Nao achei a .venv & pause & exit /b 1)
for %%A in (2024 2023) do (
  echo.
  echo ===================== ANO %%A =====================
  %PY% baixar_bases_anac.py %%A
)
echo.
echo Pronto. Pode fechar esta janela.
pause
