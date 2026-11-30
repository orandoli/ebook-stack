<#
  install-zlib-host.ps1 —— 不用 Docker，直接在 Windows 上装 zlib CLI
  用法：
    .\scripts\install-zlib-host.ps1              # 装到 ebook-stack\tools\zlib
    .\scripts\install-zlib-host.ps1 -AddToPath   # 顺手加进用户 PATH
#>
[CmdletBinding()]
param(
  [string]$Version = 'v0.0.16',
  [string]$Mirror = '',
  [switch]$AddToPath
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$toolDir = Join-Path $root 'tools\zlib'
New-Item -ItemType Directory -Force -Path $toolDir | Out-Null

$exe = Join-Path $toolDir 'zlib.exe'
if (Test-Path $exe) {
  Write-Host "已经装好了：$exe" -ForegroundColor Green
} else {
  $ver = $Version.TrimStart('v')
  $url = "${Mirror}https://github.com/heartleo/zlib/releases/download/$Version/zlib_${ver}_windows_x86_64.zip"
  $zip = Join-Path $toolDir 'zlib.zip'
  Write-Host "下载 $url" -ForegroundColor Cyan
  curl.exe -fsSL --retry 3 -o $zip $url
  if ($LASTEXITCODE -ne 0) { throw "下载失败。国内网络加 -Mirror https://ghproxy.net/ 再试" }
  Expand-Archive -Path $zip -DestinationPath $toolDir -Force
  Remove-Item $zip -Force
  $found = Get-ChildItem $toolDir -Filter 'zlib.exe' -Recurse | Select-Object -First 1
  if (-not $found) { throw '解压后没找到 zlib.exe，看看压缩包结构变了' }
  if ($found.DirectoryName -ne $toolDir) { Copy-Item $found.FullName $exe -Force }
  Write-Host "装好了：$exe" -ForegroundColor Green
}

& $exe version

if ($AddToPath) {
  $userPath = [Environment]::GetEnvironmentVariable('Path', 'User')
  if ($userPath -notlike "*$toolDir*") {
    [Environment]::SetEnvironmentVariable('Path', "$userPath;$toolDir", 'User')
    Write-Host "已加进用户 PATH，重开终端后直接敲 zlib" -ForegroundColor Green
  } else {
    Write-Host "PATH 里已经有了" -ForegroundColor Green
  }
}

Write-Host ""
Write-Host "接下来：" -ForegroundColor Cyan
Write-Host "  & '$exe' doctor"
Write-Host "  & '$exe' login --domain https://z-lib.gd"
Write-Host "  & '$exe' search '三体' --json --count 5"
Write-Host "  & '$exe' download 'id:hash' --dir '$root\data\ingest'"
