$ErrorActionPreference = 'Stop'
$Port = 8765
$LogPath = Join-Path $PSScriptRoot 'launcher.log'

function Write-LauncherLog {
    param([Parameter(Mandatory = $true)][string]$Message)
    $line = '{0} [cleanup] {1}' -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $Message
    Add-Content -LiteralPath $LogPath -Value $line -Encoding UTF8
}

function Get-ListenerProcessIds {
    $ids = @()
    $getNetCommand = Get-Command -Name Get-NetTCPConnection -ErrorAction SilentlyContinue
    if ($null -ne $getNetCommand) {
        try {
            $ids = @(
                Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction Stop |
                    Select-Object -ExpandProperty OwningProcess -Unique
            )
        }
        catch {
            Write-LauncherLog "Get-NetTCPConnection failed; falling back to netstat: $($_.Exception.Message)"
        }
    }

    if ($ids.Count -eq 0) {
        $netstatPath = Join-Path $env:SystemRoot 'System32\netstat.exe'
        $lines = & $netstatPath -ano -p tcp 2>$null
        foreach ($line in $lines) {
            if ($line -match ('^\s*TCP\s+\S+:' + $Port + '\s+\S+\s+LISTENING\s+(\d+)\s*$')) {
                $ids += [uint32]$Matches[1]
            }
        }
        $ids = @($ids | Sort-Object -Unique)
    }
    return $ids
}

try {
    Write-LauncherLog "Checking TCP port $Port for a stale companion."
    $listenerIds = @(Get-ListenerProcessIds)
    if ($listenerIds.Count -eq 0) {
        Write-LauncherLog "Port $Port is already free."
        exit 0
    }

    # Validate every owner before stopping anything. Port 8765 is reserved for
    # Message Studio; do not terminate an unrelated listener by mistake.
    $targets = @()
    foreach ($listenerId in $listenerIds) {
        $processInfo = Get-CimInstance -ClassName Win32_Process `
            -Filter "ProcessId = $listenerId" -ErrorAction Stop
        if ($null -eq $processInfo) {
            continue
        }

        $processName = [string]$processInfo.Name
        $commandLine = [string]$processInfo.CommandLine
        $isPython = $processName -match '^(?i:python|pythonw|py|pyw)\.exe$'
        $isCompanion = ($commandLine -match '(?i)server\.py') -and
                       ($commandLine -match '(?i)companion')

        if (-not ($isPython -and $isCompanion)) {
            Write-LauncherLog ("Refusing to stop port owner PID {0} ({1}); command line did not identify a Message Studio companion. {2}" -f $listenerId, $processName, $commandLine)
            exit 2
        }

        $targets += [pscustomobject]@{
            Id = [uint32]$listenerId
            Name = $processName
            CommandLine = $commandLine
        }
    }

    foreach ($target in $targets) {
        Write-LauncherLog ("Stopping stale companion PID {0}: {1}" -f $target.Id, $target.CommandLine)
        Stop-Process -Id $target.Id -Force -ErrorAction Stop
    }

    Start-Sleep -Milliseconds 900
    $remaining = @(Get-ListenerProcessIds)
    if ($remaining.Count -gt 0) {
        Write-LauncherLog ("Port {0} is still occupied by PID(s): {1}" -f $Port, ($remaining -join ', '))
        exit 3
    }

    Write-LauncherLog "Stale Message Studio companion stopped; port $Port is free."
    exit 0
}
catch {
    Write-LauncherLog "Cleanup failed: $($_.Exception.Message)"
    exit 1
}
