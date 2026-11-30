<#
  deploy.ps1 —— 一键部署电子书栈
  用法：
    .\scripts\deploy.ps1              # 核心服务
    .\scripts\deploy.ps1 -All         # 核心 + 全部可选 profile
    .\scripts\deploy.ps1 -BuildZlib   # 顺带构建 zlib CLI 镜像
#>
[CmdletBinding()]
param(
  [switch]$All,
  [switch]$BuildZlib,
  [switch]$SkipPull
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
. (Join-Path $PSScriptRoot '_ports.ps1')

function Invoke-Native {
  param([scriptblock]$Cmd)
  $old = $ErrorActionPreference
  $ErrorActionPreference = 'Continue'
  try { & $Cmd 2>&1 | Out-Null } finally { $ErrorActionPreference = $old }
  return $LASTEXITCODE
}

function Wait-Docker {
  param([int]$TimeoutSec = 240)
  $deadline = (Get-Date).AddSeconds($TimeoutSec)
  while ((Get-Date) -lt $deadline) {
    if ((Invoke-Native { docker info --format '{{.ServerVersion}}' }) -eq 0) { return $true }
    Start-Sleep -Seconds 3
  }
  return $false
}

Write-Host "[1/5] 检查 Docker 引擎..." -ForegroundColor Cyan
if ((Invoke-Native { docker info --format '{{.ServerVersion}}' }) -ne 0) {
  $dd = @(
    "$env:ProgramFiles\Docker\Docker\Docker Desktop.exe",
    "$env:LOCALAPPDATA\Docker\Docker Desktop.exe"
  ) | Where-Object { Test-Path $_ } | Select-Object -First 1
  if (-not $dd) { throw "没找到 Docker Desktop，先装 Docker 再跑这个脚本。" }
  Write-Host "     引擎没起来，正在拉起 Docker Desktop..." -ForegroundColor Yellow
  Start-Process -FilePath $dd | Out-Null
  if (-not (Wait-Docker)) { throw "等了 4 分钟 Docker 引擎还是没起来，手动开一下 Docker Desktop 再重跑。" }
}
Write-Host "     Docker 引擎 OK: $(docker version --format '{{.Server.Version}}')"

Write-Host "[2/5] 创建目录结构..." -ForegroundColor Cyan
$dirs = @(
  'data/cwa-config','data/calibre-config','data/kavita-config','data/abs-config','data/abs-metadata',
  'data/shelfmark-config','data/zlib-home','data/harvest','data/library','data/ingest',
  'data/media/comics','data/media/audiobooks',
  'data/grimmory-config','data/grimmory-db','data/lanraragi-db','data/lanraragi-thumbnails',
  'data/e2a/ebooks','data/e2a/audiobooks','data/e2a/models','data/e2a/voices','data/e2a/tmp',
  'backup'
)
foreach ($d in $dirs) { New-Item -ItemType Directory -Force -Path (Join-Path $root $d) | Out-Null }
Write-Host "     $($dirs.Count) 个目录就绪"

if (-not (Test-Path (Join-Path $root '.env'))) {
  Copy-Item (Join-Path $root '.env.example') (Join-Path $root '.env')
  Write-Host "     已从 .env.example 生成 .env" -ForegroundColor Yellow
}

Write-Host "[3/5] 校验 compose 配置..." -ForegroundColor Cyan
docker compose --profile harvest --profile tools --profile tts --profile manga --profile library --profile maintenance config -q
if ($LASTEXITCODE -ne 0) { throw "compose 文件有问题，看上面的报错。" }
Write-Host "     配置合法"

if (-not $SkipPull) {
  Write-Host "[4/5] 拉镜像（第一次会比较久，几个 G）..." -ForegroundColor Cyan
  $profiles = @()
  if ($All) { $profiles = @('--profile','tools','--profile','tts','--profile','manga','--profile','library') }
  docker compose @profiles pull
}

if ($BuildZlib) {
  Write-Host "     构建 zlib CLI 镜像..." -ForegroundColor Cyan
  docker compose --profile tools build zlib
}

Write-Host "[5/5] 启动..." -ForegroundColor Cyan
$upProfiles = @()
if ($All) { $upProfiles = @('--profile','tools','--profile','tts','--profile','manga','--profile','library') }
docker compose @upProfiles up -d

Start-Sleep -Seconds 6
docker compose ps

$ip = (Get-NetIPAddress -AddressFamily IPv4 |
       Where-Object { $_.IPAddress -notlike '127.*' -and $_.IPAddress -notlike '169.254.*' } |
       Select-Object -First 1).IPAddress
if (-not $ip) { $ip = '127.0.0.1' }

$ports = Get-StackPorts -Root $root
Write-Host ""
Write-Host "部署完成，入口如下：" -ForegroundColor Green
Write-Host "  总入口      http://${ip}:$($ports.LANDING)/"
Write-Host "  书库 CWA    http://${ip}:$($ports.CWA)/      (默认 admin / admin123，登录后立刻改)"
Write-Host "  Z-Lib 网关  http://${ip}:$($ports.ZWEB)/      (探头登录一次，之后点一下就入库)"
Write-Host "  搜书        http://${ip}:$($ports.SHELFMARK)/"
Write-Host "  漫画 Kavita http://${ip}:$($ports.KAVITA)/      (首次进站建库，路径填 /library 和 /comics)"
Write-Host "  有声书 ABS  http://${ip}:$($ports.ABS)/     (首次进站建库，路径填 /audiobooks)"
Write-Host ""
Write-Host "下一步看 README.md 的『首次配置』一节。" -ForegroundColor Cyan
