# Run with Python 3.12 and PyInstaller 6 installed.
[CmdletBinding()]
param(
    [string] $Output = (Join-Path $env:USERPROFILE 'Documents\ChatGPT\general\outputs'),
    [string] $Build = (Join-Path $env:USERPROFILE 'Documents\ChatGPT\general\.work\poe2-build')
)
$ErrorActionPreference = 'Stop'
$Output = [IO.Path]::GetFullPath($Output)
$Build = [IO.Path]::GetFullPath($Build)
[IO.Directory]::CreateDirectory($Build) | Out-Null
$saveConfig = $env:PYINSTALLER_CONFIG_DIR
try {
    $env:PYINSTALLER_CONFIG_DIR = Join-Path $Build 'config'
    python -B -m unittest discover -s $PSScriptRoot
    if ($LASTEXITCODE -ne 0) { throw 'Tests failed' }
    python -B -m PyInstaller --noconfirm --onefile --windowed --noupx --log-level WARN --distpath $Output --workpath (Join-Path $Build 'work') --specpath $Build --name ExileForge --icon (Join-Path $PSScriptRoot 'ui\app.ico') --add-data "$PSScriptRoot\ui;ui" --add-data "$PSScriptRoot\data;data" (Join-Path $PSScriptRoot 'app.py')
    if ($LASTEXITCODE -ne 0) { throw 'Packaging failed' }
    $exe = Join-Path $Output 'ExileForge.exe'
    $process = Start-Process -FilePath $exe -ArgumentList '--self-test' -WindowStyle Hidden -Wait -PassThru
    if ($process.ExitCode -ne 0) { throw 'Packaged application self-test failed' }
    Get-Item -LiteralPath $exe | Select-Object FullName, Length
} finally {
    $env:PYINSTALLER_CONFIG_DIR = $saveConfig
}
