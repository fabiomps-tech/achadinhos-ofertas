# Cria (ou atualiza) a tarefa "Agendar Shorts YouTube" no Agendador do Windows.
# Todo dia as 06:20 gera 4 Shorts e AGENDA no YouTube (sem --publish-now),
# ocupando os horarios livres de YOUTUBE_PUBLISH_HOURS do .env.
$pasta  = 'C:\Users\Acer\Documents\gemini'
$python = 'C:\Users\Acer\AppData\Local\Programs\Python\Python311\python.exe'
$cmd    = "/c cd /d `"$pasta`" && echo ==== AGENDAMENTO %date% %time% ==== >> output\plantao_bf.log && `"$python`" main.py --publish-shorts 4 --no-bf-check >> output\plantao_bf.log 2>&1 && echo ==== fim agendamento %time% ==== >> output\plantao_bf.log"

$acao     = New-ScheduledTaskAction -Execute 'cmd.exe' -Argument $cmd -WorkingDirectory $pasta
$gatilho  = New-ScheduledTaskTrigger -Daily -At '06:20'
$config   = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 1)

Register-ScheduledTask -TaskName 'Agendar Shorts YouTube' -Action $acao -Trigger $gatilho -Settings $config -Description 'Gera 4 Shorts/dia e agenda no YouTube' -Force | Out-Null
Get-ScheduledTaskInfo -TaskName 'Agendar Shorts YouTube' | Format-List TaskName,NextRunTime
