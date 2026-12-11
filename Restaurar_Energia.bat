@echo off
title Radar Hardware BR - Restaurar Energia Padrao
echo Restaurando economia de energia normal do notebook (na tomada)...
powercfg /change monitor-timeout-ac 10
powercfg /change standby-timeout-ac 30
echo Pronto! Tela apaga em 10 min e notebook suspende em 30 min na tomada.
pause
