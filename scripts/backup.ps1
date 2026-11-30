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
$harvesterWasRunning = -not [string]::IsNullOrWhiteSpace((docker ps -q -f "name=^/ebook-harvester$" -f "status=running" 2>$null))
Invoke-Native { docker compose --profile harvest stop cwa shelfmark kavita audiobookshelf zweb harvester } | Out-Null

$tar = Join-Path $outDir "ebook-stack-$stamp.tar.gz"
$stateDb = Join-Path $root 'data/zlib-home/state.db'
try {
  # 对 SQLite state.db 执行 WAL checkpoint，确保归档中的 state.db 完整一致
  if ((Test-Path $stateDb) -and (Get-Command python -ErrorAction SilentlyContinue)) {
    Write-Host "校验并合并 SQLite WAL (data/zlib-home/state.db)..." -ForegroundColor Cyan
    $oldEap = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
      python -c "import sqlite3, sys; c = sqlite3.connect(sys.argv[1]); c.execute('PRAGMA wal_checkpoint(TRUNCATE)'); c.close()" $stateDb
    } finally {
      $ErrorActionPreference = $oldEap
    }
    if ($LASTEXITCODE -ne 0) {
      Write-Host "     SQLite WAL checkpoint 跳过，将一并归档 state.db 与 WAL/SHM 文件" -ForegroundColor Yellow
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
  Write-Host "重启服务..." -ForegroundColor Cyan
  Invoke-Native { docker compose start cwa shelfmark kavita audiobookshelf zweb } | Out-Null
  if ($harvesterWasRunning) {
    Invoke-Native { docker compose --profile harvest start harvester } | Out-Null
  }
}

$mb = (Get-Item $tar).Length / 1MB
Write-Host ("完成：{0} ({1:N1} MB)" -f $tar, $mb) -ForegroundColor Green
