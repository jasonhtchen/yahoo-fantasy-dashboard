@echo off
setlocal
cd /d "%~dp0" || exit /b 1
if not exist "run_pipeline.bat" (
 echo Put this file in the project automation folder beside run_pipeline.bat.
 pause
 exit /b 1
)
if not exist "..\data\delivery\fantasy_latest.sqlite3" (
 echo Run run_pipeline.bat successfully first.
 pause
 exit /b 1
)
echo YahooFantasyLocal - replace all daily triggers with 13:30, 15:15 and 16:30 Taiwan time.
choice /C YN /M "Install or update"
if errorlevel 2 exit /b 0
if not errorlevel 1 exit /b 1
set "YF_INSTALL=%~f0"
powershell.exe -NoProfile -Command "$src=[IO.File]::ReadAllText($env:YF_INSTALL); & ([scriptblock]::Create(($src -split '(?m)^# POWERSHELL START',2)[1]))"
set "rc=%errorlevel%"
if not "%rc%"=="0" echo Schedule setup or verification failed. Check the error above.
pause
exit /b %rc%
# POWERSHELL START
$ErrorActionPreference='Stop'
if ([TimeZoneInfo]::Local.Id -ne 'Taipei Standard Time') {
    throw 'Set Windows time zone to Taipei (UTC+08:00) before running this installer.'
}
$name='YahooFantasyLocal'
$folder=(Get-Location).Path
$times=@('13:30','15:15','16:30')
$triggers=foreach ($time in $times) {
    $at=[datetime]::ParseExact($time,'HH:mm',[cultureinfo]::InvariantCulture)
    if ($at -le (Get-Date)) { $at=$at.AddDays(1) }
    New-ScheduledTaskTrigger -Daily -At $at
}
$existing=Get-ScheduledTask -TaskPath '\' | Where-Object { $_.TaskName -eq $name }
if ($existing) {
    $actions=@($existing.Actions)
    if ($actions.Count -ne 1 -or $actions[0].WorkingDirectory -ne $folder -or
        $actions[0].Arguments -ne '/d /c run_pipeline.bat --scheduled' -or
        $actions[0].Execute -ne $env:ComSpec) {
        throw 'Different task with the same name. Existing task was not changed.'
    }
    Set-ScheduledTask -TaskName $name -TaskPath '\' -Trigger $triggers | Out-Null
} else {
    $action=New-ScheduledTaskAction -Execute $env:ComSpec -Argument '/d /c run_pipeline.bat --scheduled' -WorkingDirectory $folder
    $principal=New-ScheduledTaskPrincipal -UserId ([System.Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType Interactive -RunLevel Limited
    $opts=New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 45)
    Register-ScheduledTask -TaskName $name -TaskPath '\' -Trigger $triggers -Action $action -Settings $opts -Principal $principal | Out-Null
}
$task=Get-ScheduledTask -TaskName $name -TaskPath '\'
$actual=@($task.Triggers | ForEach-Object { ([datetime]$_.StartBoundary).ToString('HH:mm',[cultureinfo]::InvariantCulture) } | Sort-Object)
if (($actual -join ',') -ne ($times -join ',') -or $task.State -eq 'Disabled') { throw 'Verify triggers and enabled state in Task Scheduler.' }
Write-Host ('VERIFIED YahooFantasyLocal: '+($actual -join ', '))
Write-Host 'Next run:' (Get-ScheduledTaskInfo -TaskName $name -TaskPath '\').NextRunTime
