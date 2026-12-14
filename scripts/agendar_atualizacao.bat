@echo off
REM ==========================================================================
REM agendar_atualizacao.bat - rodar UMA vez. Cria no Agendador de Tarefas do
REM   Windows a tarefa "Acolhe Aero - atualizar dados ANAC":
REM     todo dia às 07:00  ->  atualizar_dados.bat
REM     se o PC estiver desligado às 07:00, roda assim que ligar
REM   Para apagar a tarefa:  agendar_atualizacao.bat --remover
REM ==========================================================================
chcp 65001 >nul
cd /d "%~dp0"
set TAREFA=Acolhe Aero - atualizar dados ANAC
if /i "%~1"=="--remover" (
  powershell -NoProfile -Command "Unregister-ScheduledTask -TaskName '%TAREFA%' -Confirm:$false"
  echo Tarefa removida.
  pause
  exit /b
)
powershell -NoProfile -Command ^
  "$acao = New-ScheduledTaskAction -Execute '%~dp0atualizar_dados.bat' -WorkingDirectory '%~dp0';" ^
  "$quando = New-ScheduledTaskTrigger -Daily -At 07:00;" ^
  "$config = New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Hours 3);" ^
  "Register-ScheduledTask -TaskName '%TAREFA%' -Action $acao -Trigger $quando -Settings $config -Force | Out-Null"
if errorlevel 1 (echo Nao consegui criar a tarefa. & pause & exit /b 1)
echo.
echo Pronto! A tarefa "%TAREFA%" vai rodar todo dia as 07:00.
echo Para testar agora: abra o Agendador de Tarefas, clique com o botao direito nela e "Executar".
echo Ou rode: atualizar_dados.bat --so-verificar
echo.
pause
