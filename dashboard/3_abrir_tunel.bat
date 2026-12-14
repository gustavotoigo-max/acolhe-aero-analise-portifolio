@echo off
REM ==========================================================================
REM 3_abrir_tunel.bat - publica o dashboard na internet (opcional)
REM   Usa o Cloudflare Tunnel "rapido": nao precisa de conta nem abrir porta.
REM   Ele mostra um link https://....trycloudflare.com  -> mande esse link.
REM   O link muda cada vez que abrir o tunel. Fechar a janela = link sai do ar.
REM   Precisa do 2_iniciar_dashboard.bat aberto ao mesmo tempo.
REM ==========================================================================
chcp 65001 >nul
where cloudflared >nul 2>nul || (
  echo cloudflared nao encontrado. Instalando pelo winget...
  winget install --id Cloudflare.cloudflared -e --accept-source-agreements --accept-package-agreements
  echo.
  echo Instalado. FECHE esta janela e abra o 3_abrir_tunel.bat de novo.
  pause & exit /b 0
)
echo Procure abaixo a linha com https://....trycloudflare.com
echo.
cloudflared tunnel --url http://127.0.0.1:3000
pause
