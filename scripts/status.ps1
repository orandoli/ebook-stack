<#
  status.ps1 —— 看谁活着、谁挂了、端口通不通
#>
$ErrorActionPreference = 'Continue'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
. (Join-Path $PSScriptRoot '_ports.ps1')
$ports = Get-StackPorts -Root $root

docker compose ps

$probe = @(
  @{n='总入口';   p=$ports.LANDING},
  @{n='CWA 书库'; p=$ports.CWA},
  @{n='Calibre';  p=$ports.CALIBRE_GUI},
  @{n='Kavita';   p=$ports.KAVITA},
  @{n='ABS';      p=$ports.ABS},
  @{n='Shelfmark';p=$ports.SHELFMARK},
  @{n='Z-Lib 网关';p=$ports.ZWEB},
  @{n='LANraragi';p=$ports.LANRARAGI},
  @{n='Grimmory'; p=$ports.GRIMMORY},
  @{n='E2A';      p=$ports.E2A}
)

Write-Host ""
Write-Host "端口探测：" -ForegroundColor Cyan
foreach ($x in $probe) {
  $ok = $false
  try {
    $c = New-Object System.Net.Sockets.TcpClient
    $ok = $c.ConnectAsync('127.0.0.1', $x.p).Wait(800)
    $c.Close()
  } catch { $ok = $false }
  $mark = if ($ok) { 'UP  ' } else { 'DOWN' }
  $color = if ($ok) { 'Green' } else { 'DarkGray' }
  Write-Host ("  [{0}] {1,-11} :{2}" -f $mark, $x.n, $x.p) -ForegroundColor $color
}

Write-Host ""
Write-Host "磁盘占用：" -ForegroundColor Cyan
if (Test-Path 'data') {
  $sz = (Get-ChildItem 'data' -Recurse -File -ErrorAction SilentlyContinue | Measure-Object Length -Sum).Sum
  Write-Host ("  data/ 共 {0:N1} GB" -f ($sz / 1GB))
}
