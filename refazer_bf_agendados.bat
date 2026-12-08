@echo off
REM Troca os Shorts BF agendados (hoje e amanha) pelo video normal. Roda uma vez so.
cd /d C:\Users\Acer\Documents\gemini
if exist output\refazer_bf_feito.flag exit /b 0
echo ==== REFAZER BF AGENDADOS %date% %time% ==== >> output\plantao_bf.log
"C:\Users\Acer\AppData\Local\Programs\Python\Python311\python.exe" refazer_bf_agendados.py >> output\plantao_bf.log 2>&1
echo ok> output\refazer_bf_feito.flag
echo ==== fim refazer %time% ==== >> output\plantao_bf.log
exit /b 0
