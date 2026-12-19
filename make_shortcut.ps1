# Creates Voxkey.lnk: a shortcut that starts Voxkey with no console window.
# Run once from the Voxkey folder:  powershell -ExecutionPolicy Bypass -File make_shortcut.ps1
# Add -Startup to also start Voxkey automatically at every Windows login.
param([switch]$Startup)

$here = $PSScriptRoot
$pythonw = Join-Path $here ".venv\Scripts\pythonw.exe"
if (-not (Test-Path $pythonw)) {
    Write-Error "Not found: $pythonw. Create the virtual environment first (see README, Installation)."
    exit 1
}

function New-VoxkeyShortcut([string]$path) {
    $sc = (New-Object -ComObject WScript.Shell).CreateShortcut($path)
    $sc.TargetPath = $pythonw
    $sc.Arguments = '"' + (Join-Path $here "voxkey.py") + '"'
    $sc.WorkingDirectory = $here
    $sc.Description = "Voxkey dictation: hold Right Ctrl and speak"
    $sc.Save()
    Write-Host "Created $path"
}

New-VoxkeyShortcut (Join-Path $here "Voxkey.lnk")
if ($Startup) {
    New-VoxkeyShortcut (Join-Path ([Environment]::GetFolderPath("Startup")) "Voxkey.lnk")
}
