@echo off
REM Plantao Black Friday sem IA (substitui o cron do Antigravity enquanto a cota estiver esgotada)
cd /d C:\Users\Acer\Documents\gemini
REM TRAVA: a publicacao roda no GitHub Actions; apague NUVEM_ATIVA.flag para voltar ao PC
if exist NUVEM_ATIVA.flag exit /b 0
if not exist output\agendamento_shorts_criado.flag call criar_agendamento.bat
if not exist output\refazer_bf_feito.flag call refazer_bf_agendados.bat
echo ==== %date% %time% ==== >> output\plantao_bf.log
"C:\Users\Acer\AppData\Local\Programs\Python\Python311\python.exe" main.py --once >> output\plantao_bf.log 2>&1
"C:\Users\Acer\AppData\Local\Programs\Python\Python311\python.exe" main.py --publish-shorts 2 --publish-now --no-bf-check >> output\plantao_bf.log 2>&1
"C:\Users\Acer\AppData\Local\Programs\Python\Python311\python.exe" cf_pages_upload.py >> output\plantao_bf.log 2>&1
echo ==== fim %time% ==== >> output\plantao_bf.log
exit /b 0
