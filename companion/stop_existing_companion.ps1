$ErrorActionPreference = 'Stop'
$Port = 8765
$LogPath = Join-Path $PSScriptRoot 'launcher.log'

function Write-LauncherLog {
    param([string]$Message)
    Add-Content -LiteralPath $LogPath -Value ('{0} [cleanup] {1}' -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $Message) -Encoding UTF8
}

function Get-ListenerProcessIds {
    $ids = @()
    try {
        $connections = @(Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction Stop)
        $ids = @($connections | Select-Object -ExpandProperty OwningProcess -Unique)
    } catch {
        Write-LauncherLog "Get-NetTCPConnection unavailable: $($_.Exception.Message)"
    }
    if ($ids.Count -eq 0) {
        $netstat = Join-Path $env:SystemRoot 'System32\netstat.exe'
        foreach ($line in (& $netstat -ano -p tcp 2>$null)) {
            if ($line -match ('^\s*TCP\s+\S+:' + $Port + '\s+\S+\s+LISTENING\s+(\d+)\s*$')) {
                $ids += [uint32]$Matches[1]
            }
        }
        $ids = @($ids | Sort-Object -Unique)
    }
    return $ids
}

try {
    Write-LauncherLog "Checking TCP port $Port."
    $listenerIds = @(Get-ListenerProcessIds)
    if ($listenerIds.Count -eq 0) {
        Write-LauncherLog "Port $Port is free."
        exit 0
    }

    $targets = @()
    foreach ($listenerId in $listenerIds) {
        $processInfo = Get-CimInstance -ClassName Win32_Process -Filter "ProcessId = $listenerId" -ErrorAction Stop
        if ($null -eq $processInfo) {
            Write-LauncherLog "Could not retrieve Win32_Process details for listener PID $listenerId; refusing to stop it."
            exit 2
        }
        $processName = [string]$processInfo.Name
        $commandLine = [string]$processInfo.CommandLine
        $isPython = $processName -match '^(?i:python|pythonw|py|pyw)\.exe$'
        $hasServerScript = $commandLine -match '(?i)(^|[\\/\" ])server\.py([\" ]|$)'
        $hasProjectMarker = ($commandLine -match '(?i)message[-_ ]?studio') -or ($commandLine -match '(?i)[\\/]companion[\\/]')

        if (-not ($isPython -and $hasServerScript -and $hasProjectMarker)) {
            Write-LauncherLog ("Refusing to stop PID {0}. Name='{1}' CommandLine='{2}'" -f $listenerId, $processName, $commandLine)
            exit 2
        }
        $targets += [uint32]$listenerId
    }

    foreach ($targetId in $targets) {
        Write-LauncherLog "Stopping identified Message Studio companion PID $targetId."
        Stop-Process -Id $targetId -Force -ErrorAction Stop
    }

    for ($i = 0; $i -lt 20; $i++) {
        Start-Sleep -Milliseconds 250
        if (@(Get-ListenerProcessIds).Count -eq 0) {
            Write-LauncherLog "Port $Port is free after cleanup."
            exit 0
        }
    }

    Write-LauncherLog "Port $Port remains occupied after attempting to stop known companion PID(s): $($targets -join ', ')."
    exit 3
} catch {
    Write-LauncherLog "Cleanup exception: $($_.Exception.Message)"
    exit 1
}
