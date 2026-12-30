# Installs Cela, or brings its newest version, in Windows PowerShell 5.1 or later and with
# no administrator:
#
#   irm https://raw.githubusercontent.com/aalma-share/cela/main/install/get.ps1 | iex
#
# It brings one file, looks that it is the one that was published with this script, and runs
# the install.ps1 inside. Everything of Cela's goes in the folder cela, in the user's own
# folder. install/package.py writes the version, the address and the fingerprint below.

# All of it is one block, so nothing runs when only a part of it arrived.
& {
    $ErrorActionPreference = 'Stop'
    # Without it, what comes is slowed down by the bar that shows how it goes.
    $ProgressPreference = 'SilentlyContinue'
    $version = '0.17.0'
    $address = 'https://raw.githubusercontent.com/aalma-share/cela/main'
    $fingerprint = '2fffc7c3a14161dabfca41c8d3a2bd67c5e61df9aba1e064bd0dfa0d33b8dc49'
    $program = Join-Path $env:USERPROFILE 'cela\program'
    $isFirst = -not (Test-Path -LiteralPath (Join-Path $program 'in-use'))
    $place = Join-Path ([IO.Path]::GetTempPath()) "cela-$([guid]::NewGuid().ToString('N'))"
    $null = New-Item -ItemType Directory -Path $place
    $status = 1
    try {
        $zip = Join-Path $place "cela-$version.zip"
        Write-Host "Bringing Cela $version"
        Invoke-WebRequest -UseBasicParsing -Uri "$address/install/cela-$version.zip" -OutFile $zip
        if ((Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash -ne $fingerprint) {
            throw 'what came is not the file that was published, so nothing was installed'
        }
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        [IO.Compression.ZipFile]::ExtractToDirectory($zip, $place)
        powershell -NoProfile -ExecutionPolicy Bypass -File "$place\cela-$version\install.ps1"
        $status = $LASTEXITCODE
    }
    catch {
        Write-Host "Cela $version was not installed: $_"
    }
    finally {
        Remove-Item -LiteralPath $place -Recurse -Force -ErrorAction SilentlyContinue
    }
    if ($status -ne 0) { return }
    # A window that was open already does not hear that PATH changed.
    if (($env:Path -split ';') -notcontains $program) { $env:Path += ";$program" }
    if ($isFirst) { & (Join-Path $program 'cela.cmd') page }
}
