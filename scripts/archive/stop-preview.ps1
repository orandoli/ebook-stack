<#
  stop-preview.ps1 —— 只停自己起的预览服务（按 PID 文件，不碰别的 python）
#>
$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$pidFile = Join-Path $root 'tests\.preview\server.pid'

if (-not (Test-Path $pidFile)) { Write-Host "没有 PID 文件，可能没在跑" -ForegroundColor Yellow; exit 0 }

$procId = (Get-Content $pidFile -ErrorAction SilentlyContinue) -as [int]
if (-not $procId) { Remove-Item $pidFile -Force; Write-Host "PID 文件是空的，已删" -ForegroundColor Yellow; exit 0 }

$proc = Get-Process -Id $procId -ErrorAction SilentlyContinue
if ($proc -and $proc.ProcessName -eq 'python') {
  Stop-Process -Id $procId -Force
  Write-Host "已停止 PID $procId" -ForegroundColor Green
} else {
  Write-Host "PID $procId 已经不在了" -ForegroundColor Yellow
}
Remove-Item $pidFile -Force -ErrorAction SilentlyContinue
