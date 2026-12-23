<#
.SYNOPSIS
    Register or remove the silent logon task for MMU Silent Sync local receiver.
.DESCRIPTION
    Auto-generates a local-only shared token (data/local_token.txt & extension/token.js)
    on first run, then registers and starts receiver.py via pythonw.exe with zero console window.
#>
param(
    [string]$TaskName = "MMU-Silent-Sync-Receiver",
    [switch]$Remove
)

$ErrorActionPreference = "Stop"
$ProjectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$ReceiverScript = Join-Path $ProjectDir "receiver.py"
$DataDir = Join-Path $ProjectDir "data"
$LogsDir = Join-Path $ProjectDir "logs"
$TokenTxt = Join-Path $DataDir "local_token.txt"
$TokenJs = Join-Path $ProjectDir "extension\token.js"

if ($Remove) {
    if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) {
        Stop-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
        Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
        Write-Host "[OK] Removed scheduled task: $TaskName" -ForegroundColor Green
    } else {
        Write-Host "[INFO] Scheduled task not found: $TaskName" -ForegroundColor Yellow
    }
    exit 0
}

New-Item -ItemType Directory -Path $DataDir, $LogsDir -Force | Out-Null

# Auto-generate local-only shared token (UTF-8 without BOM) if missing
if (-not (Test-Path $TokenTxt) -or -not (Test-Path $TokenJs)) {
    $bytes = New-Object byte[] 24
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    $token = ([Convert]::ToBase64String($bytes) -replace '[+/=]', '')
    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($TokenTxt, $token, $utf8NoBom)
    [System.IO.File]::WriteAllText($TokenJs, "const MMU_LOCAL_TOKEN = `"$token`";`n", $utf8NoBom)
    Write-Host "[OK] Generated local-only authentication token (gitignored)." -ForegroundColor Cyan
}

# Locate real pythonw.exe (skip WindowsApps Store alias)
$PythonW = $null
$candidates = @(
    "$env:LOCALAPPDATA\Python\bin\pythonw.exe",
    (Get-Command pythonw.exe -ErrorAction SilentlyContinue | Where-Object { $_.Source -notmatch "WindowsApps" } | Select-Object -First 1 -ExpandProperty Source)
)
foreach ($c in $candidates) {
    if ($c -and (Test-Path $c)) {
        $PythonW = $c
        break
    }
}
if (-not $PythonW) {
    throw "Could not find pythonw.exe. Please install Python 3.11+."
}

$CurrentUser = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name

$Action = New-ScheduledTaskAction `
    -Execute $PythonW `
    -Argument "`"$ReceiverScript`"" `
    -WorkingDirectory $ProjectDir

$Trigger = New-ScheduledTaskTrigger -AtLogOn -User $CurrentUser

$Settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit (New-TimeSpan -Days 0)

$Principal = New-ScheduledTaskPrincipal `
    -UserId $CurrentUser `
    -LogonType Interactive `
    -RunLevel Limited

Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $Action `
    -Trigger $Trigger `
    -Settings $Settings `
    -Principal $Principal `
    -Description "MMU Silent Sync local loopback receiver (read-only snapshot writer, no window)." `
    -Force | Out-Null

Start-ScheduledTask -TaskName $TaskName
Write-Host "[OK] Registered and started silent receiver: $TaskName" -ForegroundColor Green
Write-Host "     PythonW:   $PythonW"
Write-Host "     Listening: http://127.0.0.1:18765"
Write-Host "     Uninstall: .\setup_autostart.ps1 -Remove"
