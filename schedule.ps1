#Requires -Version 7.2
param([ValidateSet('Install','Status','Remove')][string]$Action='Status',
      [ValidateRange(5,1440)][int]$Minutes=15)
$ErrorActionPreference = 'Stop'
$name = 'AgentMemorySync-' + [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
if ($Action -eq 'Status') {
    Get-ScheduledTaskInfo -TaskName $name
    return
}
if ($Action -eq 'Remove') {
    Unregister-ScheduledTask -TaskName $name -Confirm
    return
}
if ($env:AGENT_MEMORY_HOME) {
    throw 'Scheduler supports the default data directory only. Use a custom task for a custom directory.'
}
$dir = Join-Path $HOME '.agent-memory-sync'
if (!(Test-Path -LiteralPath (Join-Path $dir 'last-ok'))) { throw 'Run sync manually first.' }
$python = Join-Path (Split-Path (Get-Command python.exe).Source) 'pythonw.exe'
if (!(Test-Path -LiteralPath $python)) { throw 'Missing pythonw.exe' }
$job = New-ScheduledTaskAction -Execute $python -Argument ('-I "' + $PSScriptRoot + '\memory.py" sync') -WorkingDirectory $PSScriptRoot
$me = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$login = New-ScheduledTaskTrigger -AtLogOn -User $me
$timer = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes($Minutes) -RepetitionInterval (New-TimeSpan -Minutes $Minutes)
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 5)
$user = New-ScheduledTaskPrincipal -UserId $me -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName $name -Action $job -Trigger @($login,$timer) -Settings $settings -Principal $user
