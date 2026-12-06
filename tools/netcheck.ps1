# Zero-network check of the built package (dist\Wodzik), before each release.
#   .\tools\netcheck.ps1 [-Seconds 90]
# 1. The bundle holds nothing that can open a connection: no _socket/_ssl, no Qt6Network, no Qt network plugins.
# 2. Wodzik.exe runs with throw-away data folders (a first start: the indexes are built) while every TCP and UDP
#    socket of it and of any child process is recorded twice a second.
# The user's instance is stopped for the run (one instance at a time) and started again from source afterwards.
# Exit code 1 if anything was found.
param([int]$Seconds = 90)
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$bundle = Join-Path $repo 'dist\Wodzik'
if (-not (Test-Path "$bundle\Wodzik.exe")) { throw "no $bundle\Wodzik.exe: run tools\build_exe.py first" }
$problems = 0

# --- 1. what the bundle contains ---------------------------------------------------
$net = Get-ChildItem $bundle -Recurse -File |
    Where-Object { $_.Name -match '^(_socket|_ssl)\.|qt6network|qtnetwork|^libssl|networkinformation|tls' }
$plugins = Get-ChildItem "$bundle\_internal\PySide6\plugins" -Directory -ErrorAction SilentlyContinue |
    Where-Object { $_.Name -match 'network|tls' }
"bundle: network modules: " + $(if ($net) { ($net | ForEach-Object Name) -join ', ' } else { 'none' })
"bundle: Qt network plugins: " + $(if ($plugins) { ($plugins | ForEach-Object Name) -join ', ' } else { 'none' })
if ($net -or $plugins) { $problems++ }
$calls = Select-String -Path "$repo\wodzik\*.py", "$repo\wodzik\*\*.py" -Pattern 'ws2_32|winhttp|wininet|urlmon|import socket|urllib|http\.client|QtNetwork' |
    Where-Object { $_.Path -notmatch 'code_words\.py' }
"code: network calls: " + $(if ($calls) { ($calls | ForEach-Object { "$($_.Filename):$($_.LineNumber)" }) -join ', ' } else { 'none' })
if ($calls) { $problems++ }

# --- 2. the running exe ------------------------------------------------------------
$tmp = Join-Path $env:TEMP ("wodzik-net-" + [guid]::NewGuid().ToString('N').Substring(0, 8))
New-Item -ItemType Directory -Force "$tmp\Roaming", "$tmp\Local" | Out-Null
$run = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run'
$autostartBefore = (Get-ItemProperty $run -ErrorAction SilentlyContinue).Wodzik

& "$repo\.venv\Scripts\python.exe" -m wodzik --quit
Start-Sleep -Milliseconds 800
Get-Process Wodzik -ErrorAction SilentlyContinue | Stop-Process -Force
Get-CimInstance Win32_Process -Filter "Name='pythonw.exe'" | Where-Object { $_.CommandLine -match '-m wodzik' } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force }

$oldAppData, $oldLocal = $env:APPDATA, $env:LOCALAPPDATA
$env:APPDATA, $env:LOCALAPPDATA = "$tmp\Roaming", "$tmp\Local"
try {
    $proc = Start-Process "$bundle\Wodzik.exe" -PassThru
} finally {
    $env:APPDATA, $env:LOCALAPPDATA = $oldAppData, $oldLocal
}

$seen = @{}
$samples = 0
$end = (Get-Date).AddSeconds($Seconds)
try {
    while ((Get-Date) -lt $end -and -not $proc.HasExited) {
        $pids = @($proc.Id) + @(Get-CimInstance Win32_Process -Filter "ParentProcessId=$($proc.Id)" | ForEach-Object ProcessId)
        foreach ($p in $pids) {
            Get-NetTCPConnection -OwningProcess $p -ErrorAction SilentlyContinue | ForEach-Object {
                $seen["TCP $($_.LocalAddress):$($_.LocalPort) -> $($_.RemoteAddress):$($_.RemotePort) $($_.State) pid $p"] = 1 }
            Get-NetUDPEndpoint -OwningProcess $p -ErrorAction SilentlyContinue | ForEach-Object {
                $seen["UDP $($_.LocalAddress):$($_.LocalPort) pid $p"] = 1 }
        }
        $samples++
        Start-Sleep -Milliseconds 500
    }
    $alive = -not $proc.HasExited
    $children = @(Get-CimInstance Win32_Process -Filter "ParentProcessId=$($proc.Id)" | ForEach-Object Name)
} finally {
    if (-not $proc.HasExited) { Stop-Process -Id $proc.Id -Force }
    Start-Sleep -Milliseconds 500
    Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue
    Start-Process "$repo\.venv\Scripts\pythonw.exe" -ArgumentList "-m", "wodzik" -WorkingDirectory $repo
}
$autostartAfter = (Get-ItemProperty $run -ErrorAction SilentlyContinue).Wodzik

"run: $samples samples over $Seconds s, still running at the end: $alive"
"run: child processes: " + $(if ($children) { $children -join ', ' } else { 'none' })
"run: sockets: $($seen.Count)"
$seen.Keys | Sort-Object | ForEach-Object { "  $_" }
"run: autostart value unchanged: " + ($autostartBefore -eq $autostartAfter)
if ($seen.Count -or $children -or -not $alive -or $autostartBefore -ne $autostartAfter) { $problems++ }
if ($problems) { "FAIL: $problems problem(s)"; exit 1 }
"OK: no network"
