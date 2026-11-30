<#
  harvest.ps1 —— 手动跑一轮入口采集

  用法：
    .\scripts\harvest.ps1                 # 采 20 个
    .\scripts\harvest.ps1 -Count 60 -Workers 8
    .\scripts\harvest.ps1 -FeedPool       # 采完灌进账号池
    .\scripts\harvest.ps1 -Json           # 输出 JSON
#>
[CmdletBinding()]
param(
  [int]$Count = 20,
  [int]$Workers = 4,
  [switch]$FeedPool,
  [switch]$Json
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
. (Join-Path $PSScriptRoot '_ports.ps1')
$ports = Get-StackPorts -Root $root

$py = (Get-Command python -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source -First 1)
if (-not $py -and (Test-Path 'E:\ProgramData\anaconda3\python.exe')) {
  $py = 'E:\ProgramData\anaconda3\python.exe'
}
if (-not $py) { throw "找不到 python，请先安装或加入 PATH" }

$script = Join-Path $root 'zweb\harvest.py'

if (-not (Test-Path $script)) { throw "找不到 $script" }

$env:PYTHONIOENCODING = 'utf-8'
$env:ZWEB_DOMAINS_FILE = Join-Path $root 'data\harvest\domains.json'
$env:ZWEB_ACCOUNTS_FILE = Join-Path $root 'data\harvest\accounts.json'
$env:ZWEB_URL = "http://127.0.0.1:$($ports.ZWEB)"

$argsList = @($script, '-n', $Count, '-w', $Workers)
if ($FeedPool) { $argsList += '--feed-pool' }
if ($Json) { $argsList += '--json' }

& $py @argsList
exit $LASTEXITCODE
