@echo off
cd /d C:\Users\Acer\Documents\gemini
if not exist output mkdir output
echo ==== TIKTOK STUDIO %date% %time% ==== >> output\auto_tiktok.log
git pull --rebase --autostash origin main >> output\auto_tiktok.log 2>&1
"C:\Users\Acer\AppData\Local\Programs\Python\Python311\python.exe" auto_tiktok_studio.py --fetch-media --max 1 --push >> output\auto_tiktok.log 2>&1
echo ==== fim tiktok studio %time% ==== >> output\auto_tiktok.log
exit /b 0
