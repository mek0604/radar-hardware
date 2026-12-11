@echo off
title Radar Hardware BR - Modo Noturno (Tela Desligada)
echo ============================================================
echo   MODO NOTURNO - RADAR HARDWARE BR
echo ============================================================
echo.
echo 1. Configurando Windows (na tomada) para NAO suspender...
powercfg /change standby-timeout-ac 0
powercfg /change hibernate-timeout-ac 0
echo 2. Configurando tela para apagar em 1 minuto (na tomada)...
powercfg /change monitor-timeout-ac 1
echo.
echo Pronto! Seu notebook continuara rodando o Radar e os alertas
echo do Telegram durante a noite com a tela apagada.
echo (Mexa o mouse ou aperte qualquer tecla para acender a tela.)
echo.
echo Apagando a tela em 5 segundos...
timeout /t 5 /nobreak >nul
powershell -NoProfile -Command "$t='[DllImport(\"user32.dll\")]public static extern int SendMessage(int hWnd,int hMsg,int wParam,int lParam);'; $u=Add-Type -MemberDefinition $t -Name 'W' -PassThru; $u::SendMessage(-1,0x0112,0xF170,2)"
