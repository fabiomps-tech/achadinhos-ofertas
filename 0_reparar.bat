@echo off
cd /d C:\Users\Acer\Documents\gemini
schtasks /create /tn "Plantao Achadinhos" /tr "C:\Users\Acer\Documents\gemini\plantao_bf.bat" /sc daily /st 08:30 /ri 120 /du 14:05 /f > output\schtasks_reparo.txt 2>&1
powershell -NoProfile -Command "$s=New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 1); Set-ScheduledTask -TaskName 'Plantao Achadinhos' -Settings $s | Out-Null; Get-ScheduledTaskInfo -TaskName 'Plantao Achadinhos' | Format-List NextRunTime,LastRunTime" >> output\schtasks_reparo.txt 2>&1
schtasks /change /tn "Plantao BF gemini" /disable >> output\schtasks_reparo.txt 2>&1
exit /b 0
