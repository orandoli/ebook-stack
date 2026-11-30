<#
  watch-preview.ps1 —— 预览服务守护：挂了自动重启
  用法：.\scripts\archive\watch-preview.ps1
  停止：Ctrl+C
#>
param([int]$Port = 8091, [int]$DelaySec = 3)

$ErrorActionPreference = 'Continue'
$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$py = 'E:\ProgramData\anaconda3\python.exe'
$script = Join-Path $PSScriptRoot 'serve_stub.py'

Write-Host "守护 $script -> http://127.0.0.1:$Port/" -ForegroundColor Cyan
$restarts = 0

while ($true) {
  $p = Start-Process -FilePath $py -ArgumentList @($script) -PassThru -NoNewWindow
  Write-Host "[$(Get-Date -Format 'HH:mm:ss')] 启动 PID $($p.Id)" -ForegroundColor Green
  $p.WaitForExit()
  $restarts++
  $code = $p.ExitCode
  Write-Host "[$(Get-Date -Format 'HH:mm:ss')] 退出 code=$code，共重启 $restarts 次，$DelaySec 秒后重来" -ForegroundColor Yellow

  # 端口可能还在 TIME_WAIT，多等一会儿
  Start-Sleep -Seconds $DelaySec
}
