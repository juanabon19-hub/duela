$ErrorActionPreference = 'Stop'
$name = 'Duela_Publicar'
$base = (Get-Location).Path
$exe = Join-Path $base '.venv\Scripts\pythonw.exe'
$arg = 'core\publicar.py auto'
$lista = Get-ScheduledTask | Where-Object { $_.TaskName -match 'Duela' -or (($_.Actions | ForEach-Object {"$($_.Execute) $($_.Arguments) $($_.WorkingDirectory)"}) -join ' ') -match 'Duela' }
foreach ($t in $lista) {
    Write-Output "$($t.TaskPath)$($t.TaskName) $($t.State)"
    if ($t.TaskName -eq $name -and $t.TaskPath -eq '\' -and $t.Actions.Execute -eq $exe -and $t.Actions.Arguments -eq $arg) { continue }
    if ($t.TaskName -eq "DuelaNBA_Actualizacion" -or ($t.TaskName -match "^Duela(NBA|NFL)?[_ -]" -and "$($t.Actions.Arguments) $($t.Actions.WorkingDirectory) $($t.Actions.Execute)" -match "Duela")) {
        if ($t.State -eq 'Running') { Stop-ScheduledTask -InputObject $t | Out-Null }
        Disable-ScheduledTask -InputObject $t | Out-Null
        Write-Output 'Tarea anterior desactivada'
    } elseif ($t.State -ne 'Disabled') { throw "Revisar tarea $($t.TaskName)" }
}
if (!$lista) { Write-Output 'Sin tareas anteriores de Duela visibles' }
if ('MODO_DUELA' -eq 'crear') {
    $min = (Get-Content config.json -Raw | ConvertFrom-Json).minutos
    $a = New-ScheduledTaskAction -Execute $exe -Argument $arg -WorkingDirectory $base
    $trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes($min) -RepetitionInterval (New-TimeSpan -Minutes $min)
    $s = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew
    Register-ScheduledTask -TaskName $name -TaskPath '\' -Action $a -Trigger $trigger -Settings $s -Force | Out-Null
    Get-ScheduledTaskInfo -TaskName $name -TaskPath '\' | Select-Object NextRunTime
}
