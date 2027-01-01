# Builds dist\Sable\Sable.exe. Needs Python, and an internet connection the first time.
$ErrorActionPreference = "Stop"
$src = $PSScriptRoot; $work = Join-Path $env:TEMP "sable-build"; $out = Join-Path $src "dist\Sable"
$py = Join-Path $work "venv\Scripts\python.exe"
if (-not (Test-Path $py)) { python -m venv (Join-Path $work "venv"); & $py -m pip install -q -r "$src\requirements.txt" pyinstaller }
& $py -m PyInstaller --noconfirm --clean --windowed --name Sable --icon "$src\sable.ico" --add-data "$src\ui;ui" --hidden-import desktop `
    --exclude-module setuptools --exclude-module pkg_resources --exclude-module tkinter --distpath "$work\dist" --workpath "$work\build" `
    --specpath "$work" --log-level WARN "$src\sable.py"
if ($LASTEXITCODE) { throw "The build failed." }
robocopy "$work\dist\Sable" $out /MIR /NFL /NDL /NJH /NJS /NP | Out-Null
Copy-Item "$src\install.cmd", "$src\install.ps1", "$src\uninstall.ps1" $out
& $py -c "import sys; sys.path.insert(0, sys.argv[1]); import updates; print(updates.VERSION)" $src | Set-Content "$out\version.txt" -Encoding Ascii
"Built $out\Sable.exe"
exit 0
