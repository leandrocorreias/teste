@echo off
REM Inicia o app e mostra o link HTTPS para abrir no celular (Windows + Docker Desktop).
cd /d "%~dp0"
echo Construindo e iniciando (a primeira vez demora alguns minutos)...
docker compose -f docker-compose.local.yml up -d --build || goto :erro
echo Aguardando o link do tunel...
for /L %%i in (1,1,60) do (
  docker compose -f docker-compose.local.yml logs tunnel 2>nul | findstr /R "https://.*trycloudflare.com" > "%TEMP%\tunel.txt" && goto :achou
  timeout /t 2 /nobreak >nul
)
echo Nao encontrei o link. Rode: docker compose -f docker-compose.local.yml logs tunnel
pause
exit /b 1
:achou
echo.
echo ======================================================
echo   Abra no celular o link https://....trycloudflare.com abaixo:
powershell -NoProfile -Command "(Get-Content $env:TEMP\tunel.txt | Select-String -Pattern 'https://[a-z0-9-]+\.trycloudflare\.com' -AllMatches).Matches | Select-Object -Last 1 -ExpandProperty Value"
echo ======================================================
echo Para parar: docker compose -f docker-compose.local.yml down
pause
exit /b 0
:erro
echo Falha ao iniciar. O Docker Desktop esta aberto?
pause
exit /b 1
