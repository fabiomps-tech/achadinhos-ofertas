@echo off
REM Gera Shorts e AGENDA no YouTube (sem --publish-now)
cd /d C:\Users\Acer\Documents\gemini
echo ==== AGENDAMENTO %date% %time% ==== >> output\plantao_bf.log
"C:\Users\Acer\AppData\Local\Programs\Python\Python311\python.exe" main.py --publish-shorts 6 --no-bf-check >> output\plantao_bf.log 2>&1
echo ==== fim agendamento %time% ==== >> output\plantao_bf.log
exit /b 0
