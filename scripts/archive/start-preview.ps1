<#
  start-preview.ps1 —— 分离式启动预览服务（脱离会话进程树）
  用法：.\scripts\archive\start-preview.ps1
  停止：.\scripts\archive\stop-preview.ps1
#>
[CmdletBinding()]
param([int]$Port = 8091)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$py = 'E:\ProgramData\anaconda3\python.exe'
$script = Join-Path $PSScriptRoot 'serve_stub.py'
$work = Join-Path $root 'tests\.preview'
$pidFile = Join-Path $work 'server.pid'
$logFile = Join-Path $work 'server.log'

New-Item -ItemType Directory -Force -Path $work | Out-Null

if (Test-Path $pidFile) {
  $old = (Get-Content $pidFile -ErrorAction SilentlyContinue) -as [int]
  if ($old) {
    $proc = Get-Process -Id $old -ErrorAction SilentlyContinue
    if ($proc -and $proc.ProcessName -eq 'python') {
      try {
        $r = Invoke-WebRequest "http://127.0.0.1:$Port/api/status" -TimeoutSec 3 -UseBasicParsing
        Write-Host "已经在跑：PID $old  HTTP $($r.StatusCode)" -ForegroundColor Green
        exit 0
      } catch {
        Write-Host "PID $old 活着但端口不通，先停掉" -ForegroundColor Yellow
        Stop-Process -Id $old -Force -ErrorAction SilentlyContinue
        Start-Sleep -Seconds 2
      }
    }
  }
}

for ($i = 0; $i -lt 20; $i++) {
  $busy = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
  if (-not $busy) { break }
  Start-Sleep -Seconds 1
}

$args2 = @{ FilePath = $py; ArgumentList = @($script); PassThru = $true; WindowStyle = 'Hidden'; RedirectStandardOutput = $logFile; RedirectStandardError = "$logFile.err"; WorkingDirectory = $root }
$p = Start-Process @args2
$p.Id | Set-Content $pidFile -Encoding ascii
Write-Host "已启动 PID $($p.Id)，日志 $logFile" -ForegroundColor Cyan

$ok = $false
for ($i = 0; $i -lt 25; $i++) {
  Start-Sleep -Milliseconds 800
  try {
    $r = Invoke-WebRequest "http://127.0.0.1:$Port/api/status" -TimeoutSec 3 -UseBasicParsing
    Write-Host "就绪：http://127.0.0.1:$Port/  HTTP $($r.StatusCode)" -ForegroundColor Green
    $ok = $true
    break
  } catch { }
}

if (-not $ok) {
  Write-Host "起不来，看日志：" -ForegroundColor Red
  Get-Content $logFile -ErrorAction SilentlyContinue | Select-Object -Last 20
  Get-Content "$logFile.err" -ErrorAction SilentlyContinue | Select-Object -Last 20
  exit 1
}
