@echo off
title Radar Hardware BR - Restaurar Energia Padrao
echo Restaurando energia normal do notebook (na tomada)...
powercfg /change monitor-timeout-ac 10
powercfg /change standby-timeout-ac 0
powercfg /change hibernate-timeout-ac 0
echo Pronto! Na tomada, a tela apaga em 10 min e o mouse acende normalmente (sem suspender).
pause
