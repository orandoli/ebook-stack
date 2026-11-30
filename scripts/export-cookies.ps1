<#
  export-cookies.ps1 —— 从 Chrome profile 导出指定域名的 cookie，转成 zlib CLI 能吃的 Netscape 格式

  原理：Chrome 的 Cookies 是 SQLite + DPAPI 加密。用 CDP（DevTools 协议）
        通过 Network.getAllCookies 拿明文，绕开解密，不碰密钥。

  用法：
    .\scripts\export-cookies.ps1 -Profile preview\_cfuser -Domain zlib.pro
    .\scripts\export-cookies.ps1 -Profile preview\_cfuser -Domain z-lib.gd -Out cookies.txt
#>
[CmdletBinding()]
param(
  [Parameter(Mandatory = $true)][string]$Profile,
  [Parameter(Mandatory = $true)][string]$Domain,
  [string]$Out,
  [int]$Port = 9334
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$profilePath = if ([System.IO.Path]::IsPathRooted($Profile)) { $Profile } else { Join-Path $root $Profile }
if (-not (Test-Path $profilePath)) { throw "profile 不存在: $profilePath" }

if (-not $Out) {
  $safe = $Domain -replace '[^a-zA-Z0-9.-]', '_'
  $Out = Join-Path $root "cookies-$safe.txt"
}

$chrome = 'C:\Program Files\Google\Chrome\Application\chrome.exe'

# 先关掉占着这个 profile 的 chrome（否则 CDP 拿不到同一份 cookie）
Get-CimInstance Win32_Process -Filter "Name='chrome.exe'" | Where-Object {
  $_.CommandLine -and $_.CommandLine -like "*$profilePath*"
} | ForEach-Object {
  Write-Host "关闭占用该 profile 的 chrome PID $($_.ProcessId)" -ForegroundColor Yellow
  Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
}
Start-Sleep -Seconds 2

Write-Host "启动 headless chrome 挂载 profile…" -ForegroundColor Cyan
$p = Start-Process -FilePath $chrome -PassThru -WindowStyle Hidden -ArgumentList @(
  '--headless=new', '--disable-gpu', '--no-first-run',
  "--user-data-dir=$profilePath",
  "--remote-debugging-port=$Port",
  '--remote-allow-origins=*',
  'about:blank'
)

$wsUrl = $null
for ($i = 0; $i -lt 30; $i++) {
  Start-Sleep -Milliseconds 500
  try {
    $v = Invoke-RestMethod "http://127.0.0.1:$Port/json/version" -TimeoutSec 2
    $wsUrl = $v.webSocketDebuggerUrl
    break
  } catch { }
}
if (-not $wsUrl) { Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue; throw '连不上 DevTools' }

# 用 .NET ClientWebSocket 走 CDP，取 cookie
$py = 'E:\ProgramData\anaconda3\python.exe'
$cookier = Join-Path $root 'scripts\cdp_cookies.py'
if (-not (Test-Path $cookier)) { throw "缺 $cookier" }

& $py $cookier $wsUrl $Domain $Out
$code = $LASTEXITCODE

Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue

if ($code -eq 0 -and (Test-Path $Out)) {
  Write-Host ""
  Write-Host "已导出: $Out" -ForegroundColor Green
  Write-Host "行数: " + ((Get-Content $Out | Measure-Object -Line).Lines)
  Write-Host ""
  Write-Host "喂给网关：" -ForegroundColor Cyan
  Write-Host "  打开 http://127.0.0.1:8091 → 登录设置 → 把 $Out 的内容整段粘进 Cookie 框"
  Write-Host "  或者命令行："
  Write-Host "  .\scripts\zlib.ps1 login --cookies $Out --domain https://$Domain"
} else {
  Write-Host "导出失败（exit=$code）" -ForegroundColor Red
  exit 1
}
