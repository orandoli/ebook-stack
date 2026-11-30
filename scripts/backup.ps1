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
$harvesterWasRunning = -not [string]::IsNullOrWhiteSpace((docker ps -q -f "name=^/ebook-harvester$" -f "status=running" 2>$null))
$zwebWasRunning = -not [string]::IsNullOrWhiteSpace((docker ps -q -f "name=^/ebook-zweb$" -f "status=running" 2>$null))

$tar = Join-Path $outDir "ebook-stack-$stamp.tar.gz"
$stateDb = Join-Path $root 'data/zlib-home/state.db'
$stateDbBackup = Join-Path $root 'data/zlib-home/state.db.backup'
$snapshotTaken = $false

# 重要：Windows Docker Desktop 绑定挂载下禁止宿主机在容器运行时打开 WAL 模式的 SQLite，
# 否则会破坏 -shm/-wal 导致 disk I/O error。容器运行时一律通过 docker exec 调用 SQLite backup API。
if ($zwebWasRunning) {
  Write-Host "通过 ebook-zweb 容器生成 SQLite 一致性快照..." -ForegroundColor Cyan
  $pySnap = "import os, sqlite3; p='/home/zlib/state.db'; b='/home/zlib/state.db.backup'; " +
            "os.path.exists(b) and os.remove(b); " +
            "s=sqlite3.connect(p) if os.path.exists(p) else None; " +
            "d=sqlite3.connect(b) if s else None; " +
            "s and (s.backup(d), d.close(), s.close())"
  if ((Invoke-Native { docker exec ebook-zweb python -c $pySnap }) -eq 0 -and (Test-Path $stateDbBackup)) {
    $snapshotTaken = $true
  } else {
    Write-Host "     容器内 SQLite 快照未生成（可能尚无 state.db），稍后停服打包" -ForegroundColor Yellow
  }
}

Write-Host "停止写库的服务..." -ForegroundColor Cyan
Invoke-Native { docker compose --profile harvest stop cwa shelfmark kavita audiobookshelf zweb harvester } | Out-Null

try {
  # 仅当 ebook-zweb 确认已停止且尚未生成容器快照时，才允许宿主机用 SQLite backup API 生成快照
  $zwebStillRunning = -not [string]::IsNullOrWhiteSpace((docker ps -q -f "name=^/ebook-zweb$" -f "status=running" 2>$null))
  if (-not $snapshotTaken -and -not $zwebStillRunning -and (Test-Path $stateDb) -and (Get-Command python -ErrorAction SilentlyContinue)) {
    Write-Host "停服状态下生成 SQLite 快照 (data/zlib-home/state.db.backup)..." -ForegroundColor Cyan
    $oldEap = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
      python -c "import sqlite3, sys; s=sqlite3.connect(sys.argv[1]); d=sqlite3.connect(sys.argv[2]); s.backup(d); d.close(); s.close()" $stateDb $stateDbBackup
    } finally {
      $ErrorActionPreference = $oldEap
    }
    if ($LASTEXITCODE -ne 0) {
      Write-Host "     SQLite 快照跳过，将直接归档 data/zlib-home" -ForegroundColor Yellow
    }
  }

  $targets = @(
    'data/cwa-config','data/kavita-config','data/abs-config',
    'data/shelfmark-config','data/zlib-home','data/harvest',
    'data/library/metadata.db','data/library/metadata_db_prefs_backup.json'
  ) | Where-Object { Test-Path $_ }

  Write-Host "打包 -> $tar" -ForegroundColor Cyan
  tar -czf $tar @targets
  if ($LASTEXITCODE -ne 0) { throw "tar 打包失败 (exit $LASTEXITCODE)" }
} finally {
  if (Test-Path $stateDbBackup) {
    Remove-Item -Force -ErrorAction SilentlyContinue $stateDbBackup
  }
  Write-Host "重启服务..." -ForegroundColor Cyan
  Invoke-Native { docker compose start cwa shelfmark kavita audiobookshelf zweb } | Out-Null
  if ($harvesterWasRunning) {
    Invoke-Native { docker compose --profile harvest start harvester } | Out-Null
  }
}

$mb = (Get-Item $tar).Length / 1MB
Write-Host ("完成：{0} ({1:N1} MB)" -f $tar, $mb) -ForegroundColor Green
