function Get-StackPorts {
  param([string]$Root = (Split-Path -Parent $PSScriptRoot))

  $ports = [ordered]@{
    LANDING         = 8888
    CWA             = 8083
    CALIBRE_GUI     = 8080
    CALIBRE_HTTPS   = 8181
    CALIBRE_CONTENT = 8081
    KAVITA          = 5000
    ABS             = 13378
    SHELFMARK       = 8084
    ZWEB            = 8090
    LANRARAGI       = 3000
    GRIMMORY        = 6060
    E2A             = 7860
  }

  foreach ($name in @('.env.example', '.env')) {
    $file = Join-Path $Root $name
    if (-not (Test-Path $file)) { continue }
    foreach ($raw in Get-Content -Path $file -Encoding UTF8) {
      $line = $raw.Trim()
      if (-not $line -or $line.StartsWith('#')) { continue }
      $idx = $line.IndexOf('=')
      if ($idx -lt 1) { continue }
      $key = $line.Substring(0, $idx).Trim()
      if (-not $key.StartsWith('PORT_')) { continue }
      $short = $key.Substring(5)
      if (-not $ports.Contains($short)) { continue }
      $val = $line.Substring($idx + 1).Trim().Trim('"', "'")
      $num = 0
      if ([int]::TryParse($val, [ref]$num) -and $num -gt 0) {
        $ports[$short] = $num
      }
    }
  }

  return $ports
}
