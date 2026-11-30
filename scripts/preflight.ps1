<#
  preflight.ps1 —— 部署前体检：Docker 引擎 / WSL / 端口 / 磁盘 / 目录
  用法：.\scripts\preflight.ps1
#>
$ErrorActionPreference = 'Continue'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
. (Join-Path $PSScriptRoot '_ports.ps1')
$ports = Get-StackPorts -Root $root

$bad = 0
function Ok($m)   { Write-Host "  [OK]   $m" -ForegroundColor Green }
function Warn($m) { Write-Host "  [WARN] $m" -ForegroundColor Yellow }
function Bad($m)  { Write-Host "  [FAIL] $m" -ForegroundColor Red; $script:bad++ }

Write-Host "1) Docker CLI" -ForegroundColor Cyan
$dv = docker --version 2>$null
if ($dv) { Ok $dv } else { Bad 'docker 命令不在 PATH 里，装 Docker Desktop' }

Write-Host "2) Docker 引擎" -ForegroundColor Cyan
docker info --format '{{.ServerVersion}}' 2>$null | Out-Null
if ($LASTEXITCODE -eq 0) {
  Ok "引擎在线：$(docker version --format '{{.Server.Version}}')"
} else {
  Bad '引擎没起来。按顺序试：'
  Write-Host '        a. 打开 Docker Desktop 图标，等鲸鱼变绿'
  Write-Host '        b. 管理员 PowerShell：Start-Service com.docker.service'
  Write-Host '        c. 还是不行就 Docker Desktop -> Settings -> General -> 勾选 Use WSL 2'
  Write-Host '        d. WSL 报 E_ACCESSDENIED：wsl --update，然后重启机器'
}

Write-Host "3) WSL 后端" -ForegroundColor Cyan
$wsl = (wsl.exe --status 2>&1 | Out-String)
if ($wsl -match 'E_ACCESSDENIED|拒绝访问') { Bad 'WSL 访问被拒，Docker Desktop 起不来就是这个原因' }
elseif ($wsl -match '默认版本|Default Version|WSL2|2') { Ok 'WSL 可用' }
else { Warn 'WSL 状态读不到（可能没装 WSL，纯 Hyper-V 后端也能跑）' }

Write-Host "4) 端口占用" -ForegroundColor Cyan
$need = @(
  $ports.LANDING, $ports.CWA, $ports.SHELFMARK, $ports.ZWEB,
  $ports.CALIBRE_GUI, $ports.CALIBRE_HTTPS, $ports.CALIBRE_CONTENT,
  $ports.KAVITA, $ports.ABS
)
foreach ($p in $need) {
  $used = Get-NetTCPConnection -LocalPort $p -State Listen -ErrorAction SilentlyContinue
  if ($used) { Bad "端口 $p 已被占用（改 .env 里的 PORT_*）" } else { Ok "端口 $p 空闲" }
}

Write-Host "5) 磁盘" -ForegroundColor Cyan
$drive = (Get-Item $root).PSDrive
$freeGB = [math]::Round($drive.Free / 1GB, 1)
if ($freeGB -lt 20) { Bad "所在盘只剩 $freeGB GB，镜像+书库建议 50 GB 以上" }
elseif ($freeGB -lt 50) { Warn "剩 $freeGB GB，够用但偏紧" }
else { Ok "剩 $freeGB GB" }

Write-Host "6) 目录与文件" -ForegroundColor Cyan
foreach ($f in @('docker-compose.yml','.env','zweb\app.py','zweb\Dockerfile','zlib\Dockerfile','landing\index.html')) {
  if (Test-Path $f) { Ok $f } else { Bad "缺文件 $f" }
}

Write-Host "7) compose 语法" -ForegroundColor Cyan
docker compose --profile tools --profile tts --profile manga --profile library --profile maintenance config -q 2>$null
if ($LASTEXITCODE -eq 0) { Ok 'compose 配置合法' } else { Bad 'compose 校验失败，跑 docker compose config 看详情' }

Write-Host ""
if ($bad -eq 0) { Write-Host "体检通过，可以 .\scripts\deploy.ps1 了" -ForegroundColor Green }
else { Write-Host "有 $bad 项没过，按上面提示修完再跑一次" -ForegroundColor Yellow }
