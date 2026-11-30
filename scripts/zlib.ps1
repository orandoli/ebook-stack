<#
  zlib.ps1 —— 在容器里跑 Z-Library CLI，下载直接落进投递箱
  用法：
    .\scripts\zlib.ps1 doctor                     # 探测当前能连的域名（先跑这个）
    .\scripts\zlib.ps1 login --domain https://z-lib.gd
    .\scripts\zlib.ps1 search "三体" --count 5
    .\scripts\zlib.ps1 tui
    .\scripts\zlib.ps1 download <book-id>
#>
param([Parameter(ValueFromRemainingArguments = $true)][string[]]$Args)

$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

if (-not $Args -or $Args.Count -eq 0) {
  $Args = @('--help')
}

docker compose --profile tools run --rm zlib @Args
