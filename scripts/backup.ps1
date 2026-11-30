<#
  backup.ps1 —— 打包配置、书库元数据、数据库
  用法：.\scripts\backup.ps1
#>
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

function Invoke-Native {
  param([scriptblock]$Cmd)
  $old = $ErrorActionPreference
  $ErrorActionPreference = 'Continue'
  try { & $Cmd 2>&1 | Out-Null } finally { $ErrorActionPreference = $old }
  return $LASTEXITCODE
}

$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$outDir = Join-Path $root 'backup'
New-Item -ItemType Directory -Force -Path $outDir | Out-Null

# 先把 SQLite / 写库服务停一停，保证一致性
Write-Host "停止写库的服务..." -ForegroundColor Cyan
Invoke-Native { docker compose stop cwa shelfmark kavita audiobookshelf zweb } | Out-Null

$tar = Join-Path $outDir "ebook-stack-$stamp.tar.gz"
try {
  $targets = @(
    'data/cwa-config','data/kavita-config','data/abs-config',
    'data/shelfmark-config','data/zlib-home',
    'data/library/metadata.db','data/library/metadata_db_prefs_backup.json'
  ) | Where-Object { Test-Path $_ }

  Write-Host "打包 -> $tar" -ForegroundColor Cyan
  tar -czf $tar @targets
  if ($LASTEXITCODE -ne 0) { throw "tar 打包失败 (exit $LASTEXITCODE)" }
} finally {
  Write-Host "重启服务..." -ForegroundColor Cyan
  Invoke-Native { docker compose start cwa shelfmark kavita audiobookshelf zweb } | Out-Null
}

$mb = (Get-Item $tar).Length / 1MB
Write-Host ("完成：{0} ({1:N1} MB)" -f $tar, $mb) -ForegroundColor Green
