@echo off
REM Cria a tarefa "Agendar Shorts YouTube" (uma vez so)
cd /d C:\Users\Acer\Documents\gemini
echo ==== CRIAR AGENDAMENTO %date% %time% ==== >> output\plantao_bf.log
powershell -NoProfile -ExecutionPolicy Bypass -File "C:\Users\Acer\Documents\gemini\criar_agendamento_shorts.ps1" >> output\plantao_bf.log 2>&1
if %errorlevel%==0 echo ok> output\agendamento_shorts_criado.flag
exit /b 0
