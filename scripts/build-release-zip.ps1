[CmdletBinding()]
param(
  [Parameter(Mandatory = $true)]
  [string]$Version,
  [string]$OutDir = '',
  [string]$GcalSecretsJson = '',
  [string]$GcalClientId = '',
  [string]$GcalClientSecret = '',
  [switch]$Portable,
  [switch]$RequireGcalOAuth
)
$ErrorActionPreference = 'Stop'

$repoRoot = Split-Path $PSScriptRoot -Parent
if (-not $OutDir) {
  $OutDir = Join-Path $repoRoot 'dist\release'
}

$safeVersion = ($Version.Trim() -replace '[^A-Za-z0-9._-]', '-')
if (-not $safeVersion) { throw 'Version is empty.' }

$stageRoot = Join-Path $OutDir ("stage-" + $safeVersion)
$bundleDir = Join-Path $stageRoot 'MMU-Academic-Agent'
$archiveTar = Join-Path $OutDir ("source-" + $safeVersion + '.tar')
$zipName = "MMU-Academic-Agent-$safeVersion-windows.zip"
$zipPath = Join-Path $OutDir $zipName
$shaPath = Join-Path $OutDir 'SHA256SUMS.txt'

if (Test-Path -LiteralPath $stageRoot) { Remove-Item -LiteralPath $stageRoot -Recurse -Force }
if (Test-Path -LiteralPath $zipPath) { Remove-Item -LiteralPath $zipPath -Force }
if (Test-Path -LiteralPath $archiveTar) { Remove-Item -LiteralPath $archiveTar -Force }
[IO.Directory]::CreateDirectory($bundleDir) | Out-Null

# Export only tracked repository files so .git, .venv, node_modules, and local private files are never bundled.
& git -C $repoRoot archive --format=tar --output=$archiveTar HEAD
if ($LASTEXITCODE -ne 0) { throw "git archive failed ($LASTEXITCODE)." }
& tar -xf $archiveTar -C $bundleDir
if ($LASTEXITCODE -ne 0) { throw "tar extract failed ($LASTEXITCODE)." }
Remove-Item -LiteralPath $archiveTar -Force

# Optionally inject Google Calendar Desktop OAuth client strictly at release packaging time (never committed to Git).
$gcalInjected = $false
$gcalTarget = Join-Path $bundleDir 'gcal-client-secrets.json'
if ($GcalSecretsJson.Trim()) {
  $parsed = $GcalSecretsJson | ConvertFrom-Json -ErrorAction Stop
  $installed = if ($parsed.installed) { $parsed.installed } else { $parsed }
  if (-not $installed.client_id -or -not ([string]$installed.client_id).Trim()) {
    throw 'GcalSecretsJson is missing client_id.'
  }
  [IO.File]::WriteAllText($gcalTarget, $GcalSecretsJson.Trim(), [Text.UTF8Encoding]::new($false))
  $gcalInjected = $true
} elseif ($GcalClientId.Trim()) {
  $payload = @{
    installed = @{
      client_id = $GcalClientId.Trim()
      client_secret = $GcalClientSecret.Trim()
    }
  } | ConvertTo-Json -Depth 4
  [IO.File]::WriteAllText($gcalTarget, $payload, [Text.UTF8Encoding]::new($false))
  $gcalInjected = $true
} elseif ($RequireGcalOAuth) {
  throw 'Missing Google Calendar OAuth secrets (set MMU_GCAL_CLIENT_ID + MMU_GCAL_CLIENT_SECRET or MMU_GCAL_CLIENT_SECRETS_JSON in GitHub Actions Secrets).'
}

if ($Portable) {
  & python (Join-Path $PSScriptRoot 'build_portable.py') $bundleDir | Out-Host
  if ($LASTEXITCODE) { throw 'Portable runtime validation failed.' }
}
Add-Type -AssemblyName System.IO.Compression.FileSystem
[IO.Compression.ZipFile]::CreateFromDirectory($bundleDir, $zipPath, [IO.Compression.CompressionLevel]::Optimal, $true)
$sha256 = [System.Security.Cryptography.SHA256]::Create()
try {
  $stream = [IO.File]::OpenRead($zipPath)
  try {
    $hash = ([BitConverter]::ToString($sha256.ComputeHash($stream)) -replace '-', '').ToLowerInvariant()
  } finally {
    $stream.Dispose()
  }
} finally {
  $sha256.Dispose()
}
[IO.File]::WriteAllText($shaPath, "$hash  $zipName`n", [Text.UTF8Encoding]::new($false))

Remove-Item -LiteralPath $stageRoot -Recurse -Force

Write-Output ([pscustomobject]@{
  status = 'ok'
  version = $safeVersion
  zip_path = $zipPath
  sha256_path = $shaPath
  sha256 = $hash
  gcal_oauth_bundled = $gcalInjected
} | ConvertTo-Json -Compress)
