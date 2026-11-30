<#
  register-harvest-task.ps1 —— 注册 Windows 计划任务，定期采集 Z-Library 入口域名

  用法：
    .\scripts\register-harvest-task.ps1                    # 每 6 小时一次
    .\scripts\register-harvest-task.ps1 -Hours 3           # 每 3 小时
    .\scripts\register-harvest-task.ps1 -Remove            # 删掉任务
#>
[CmdletBinding()]
param(
  [int]$Hours = 6,
  [switch]$Remove,
  [string]$TaskName = 'ebook-stack-harvest'
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$py = (Get-Command python -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source -First 1)
if (-not $py -and (Test-Path 'E:\ProgramData\anaconda3\python.exe')) {
  $py = 'E:\ProgramData\anaconda3\python.exe'
}
if (-not $py) { throw "找不到 python，请先安装或加入 PATH" }
$script = Join-Path $root 'zweb\harvest.py'

if ($Remove) {
  Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction SilentlyContinue
  Write-Host "已删除任务 $TaskName" -ForegroundColor Green
  exit 0
}

if (-not (Test-Path $script)) { throw "找不到 $script" }

$action = New-ScheduledTaskAction -Execute $py -Argument $script -WorkingDirectory $root
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(2) -RepetitionInterval (New-TimeSpan -Hours $Hours)
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Minutes 20)
# 用户级任务：不需要管理员权限（采集只是 HTTP 请求）
# 注意：某些受限会话里 $env:USERNAME 为空，用 .NET 兜底
$userName = $env:USERNAME
if (-not $userName) { $userName = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name }
if (-not $userName) { $userName = "$env:USERDOMAIN$env:USERNAME" }
if (-not $userName -or $userName -eq '\') { throw "取不到当前用户名，无法注册计划任务" }
Write-Host "任务归属用户: $userName"

$principal = New-ScheduledTaskPrincipal -UserId $userName -LogonType Interactive -RunLevel Limited

Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Force | Out-Null

Write-Host "已注册计划任务：$TaskName" -ForegroundColor Green
Write-Host "  每 $Hours 小时跑一次：$script"
Write-Host "  首次启动：" + (Get-Date).AddMinutes(2).ToString('HH:mm')
Write-Host ""
Write-Host "查看：" -ForegroundColor Cyan
Write-Host "  Get-ScheduledTask -TaskName $TaskName | Get-ScheduledTaskInfo"
Write-Host "  Start-ScheduledTask -TaskName $TaskName    # 立刻跑一次"
Write-Host "  .\scripts\register-harvest-task.ps1 -Remove   # 删掉"
