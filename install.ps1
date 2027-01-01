# Installs Sable for the current user: program folder, Start menu shortcut, start at sign-in, entry in Installed apps.
param([switch]$NoStart)
$ErrorActionPreference = "Stop"
$from = $PSScriptRoot; $to = Join-Path $env:LOCALAPPDATA "Programs\Sable"; $exe = "$to\Sable.exe"
if (-not (Test-Path "$from\Sable.exe")) { throw "Run this from the folder that holds Sable.exe." }
$first = -not (Test-Path $exe)
function Running { Get-Process Sable -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $exe } }
if (Running) {  # an update: close the old one first
    Start-Process $exe "--quit" -Wait
    for ($i = 0; $i -lt 40 -and (Running); $i++) { Start-Sleep -Milliseconds 250 }
    if (Running) { throw "Sable did not close. Close it in the sidebar under General, then run this again." }
}
robocopy $from $to /MIR /NFL /NDL /NJH /NJS /NP | Out-Null
if ($LASTEXITCODE -ge 8) { throw "Copying the files failed." }
Get-ChildItem $to -Recurse -File | Unblock-File  # Windows refuses to load some files that came from the internet
$s = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path ([Environment]::GetFolderPath("Programs")) "Sable.lnk"))
$s.TargetPath = $exe; $s.WorkingDirectory = $to; $s.Description = "Home screen with local AI"; $s.Save()
if ($first) {  # later on, the switch in the sidebar decides
    $run = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run"
    if (-not (Test-Path $run)) { New-Item $run -Force | Out-Null }
    Set-ItemProperty $run Sable "`"$exe`""
}
$key = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\Sable"
New-Item $key -Force | Out-Null
$values = @{ DisplayName = "Sable"; DisplayVersion = (Get-Content "$to\version.txt" -TotalCount 1); DisplayIcon = $exe; InstallLocation = $to; Publisher = "Sable"
    UninstallString = "powershell -NoProfile -ExecutionPolicy Bypass -File `"$to\uninstall.ps1`"" }
foreach ($k in $values.Keys) { Set-ItemProperty $key $k $values[$k] }
Set-ItemProperty $key NoModify 1 -Type DWord; Set-ItemProperty $key NoRepair 1 -Type DWord
if (-not $NoStart) { Start-Process $exe -WorkingDirectory $to }
"Installed to $to. Sable starts by itself when you sign in."
exit 0
