# Removes the Sable program. Settings, reminders and notes in the .sable folder stay.
$to = Join-Path $env:LOCALAPPDATA "Programs\Sable"; $exe = "$to\Sable.exe"
if (Test-Path $exe) { Start-Process $exe "--quit" -Wait }
for ($i = 0; $i -lt 40 -and (Get-Process Sable -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $exe }); $i++) { Start-Sleep -Milliseconds 250 }
Remove-Item -LiteralPath (Join-Path ([Environment]::GetFolderPath("Programs")) "Sable.lnk") -ErrorAction SilentlyContinue
Remove-ItemProperty "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run" Sable -ErrorAction SilentlyContinue
Remove-Item "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\Sable" -Recurse -ErrorAction SilentlyContinue
Set-Location $env:TEMP
if (Test-Path -LiteralPath $to) { Remove-Item -LiteralPath $to -Recurse -Force }
Write-Host "Sable is removed. Your settings and reminders are still in $env:USERPROFILE\.sable"; Start-Sleep 3
