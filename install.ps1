# Installs the version of Cela that is in this folder, or puts it in use if it is there
# already, with its files put back if any changed. The install line runs it, and so does whoever brought cela-<version>.zip by hand,
# once it is unpacked anywhere:
#
#   powershell -ExecutionPolicy Bypass -File install.ps1
#
# It goes in a folder of its own, cela\program\<version>, with its .venv, which has only pip,
# for the drivers. Its own code marks it as installed and puts it in use as the last thing,
# so one cut halfway is made again and the version in use goes on meanwhile.
# Written for Windows PowerShell 5.1, in ASCII only, with nothing that needs an administrator.

$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
if (-not (Test-Path -LiteralPath (Join-Path $root 'published'))) {
    Write-Host 'install.ps1 runs from the folder of a published version: use the install line of README.md'
    exit 1
}
$published = Get-Content -Raw -LiteralPath (Join-Path $root 'published') | ConvertFrom-Json
$version = $published.version
$program = Join-Path $env:USERPROFILE 'cela\program'
$own = Join-Path $program $version
$venvPython = Join-Path $own '.venv\Scripts\python.exe'

function Test-Runs([string]$name, [string[]]$arguments) {
    if (-not (Get-Command $name -ErrorAction SilentlyContinue)) { return $false }
    # What one that fails says on its error output is not an error here, and one that cannot
    # even be started, as the Store's Python where it is not allowed, is passed over.
    $ErrorActionPreference = 'Continue'
    try {
        & $name @arguments 2>&1 | Out-Null
        return $LASTEXITCODE -eq 0
    }
    catch { return $false }
}

function Get-Line([string]$path) {
    if (Test-Path -LiteralPath $path) { return ([IO.File]::ReadAllText($path)).Trim() }
    return ''
}

# What tells the files of a version, wherever it is, from any others: what each one has, and
# its path. What an install makes in its folder is not of the version.
function Get-Files([string]$folder) {
    foreach ($top in (Get-ChildItem -LiteralPath $folder -Force)) {
        if (@('.venv', 'installed') -contains $top.Name) { continue }
        foreach ($file in (Get-ChildItem -LiteralPath $top.FullName -Recurse -File -Force)) {
            $inside = $top.Name + $file.FullName.Substring($top.FullName.Length)
            if ($inside -match '(^|\\)__pycache__\\') { continue }
            "$((Get-FileHash -LiteralPath $file.FullName -Algorithm SHA256).Hash) $inside"
        }
    }
}

# One at a time: two would fill and delete the same folder. `cela back` takes it too.
$null = New-Item -ItemType Directory -Force -Path $program
$lock = [IO.File]::Open((Join-Path $program 'installing'), 'OpenOrCreate', 'ReadWrite', 'ReadWrite')
try {
    try { $lock.Lock(0, 1) }
    catch {
        Write-Host 'Another install of Cela is running: once it ends, install again'
        exit 1
    }

    $isThere = $false
    # That its Python finds Cela's code, and not that the code is well, which is looked at after.
    $finds = "import sys, importlib.util as u; sys.exit(u.find_spec('base') is None)"
    $inUse = Get-Line (Join-Path $program 'in-use')
    $files = Get-Line (Join-Path $own 'installed')
    if ($files -and (Test-Runs $venvPython @('-I', '-c', $finds))) {
        $isThere = $files -eq $published.files
        if (-not $isThere -and $inUse -eq $version) {
            Write-Host "Cela $version is in use here and is not the one of this folder, so it was left as it is"
            exit 1
        }
    }

    if ($isThere -and (Compare-Object -CaseSensitive @(Get-Files $root) @(Get-Files $own))) {
        Write-Host "The files of Cela $version were changed here: putting them back"
        # Without its mark, one that is cut here is installed whole the next time. The .venv
        # stays: Windows does not delete it while the page is open.
        try {
            Remove-Item -LiteralPath (Join-Path $own 'installed') -Force
            Get-ChildItem -LiteralPath $own -Force | Where-Object { $_.Name -ne '.venv' } |
                ForEach-Object { Remove-Item -LiteralPath $_.FullName -Recurse -Force }
        }
        catch {
            Write-Host "What there is in $own could not be deleted: close what uses it, and install again"
            exit 1
        }
        Get-ChildItem -LiteralPath $root | Copy-Item -Destination $own -Recurse
    }
    if (-not $isThere) {
        # That of the version in use goes first, since the drivers were made with it.
        $same = ''
        if ((Get-Line (Join-Path $program "$inUse\.venv\pyvenv.cfg")) -match '(?m)^home = (.+?)\r?$') {
            $same = "$($Matches[1])\python.exe"
        }
        # Then the versioned names. The bare one last, since it is often the Store's, which fails.
        # The launcher, py, may be told to download a Python it does not have: here it is not.
        $env:PYTHON_MANAGER_AUTOMATIC_INSTALL = 'false'
        $check = 'import sys; sys.exit(not (3, 12) <= sys.version_info[:2] <= (3, 14))'
        $candidates = @($env:CELA_PYTHON, $same, 'python3.14', 'python3.13', 'python3.12', 'py -3.14', 'py -3.13', 'py -3.12', 'python')
        $found = $null
        $prefix = @()
        foreach ($candidate in ($candidates | Where-Object { $_ })) {
            $name = $candidate
            $prefix = @()
            if ($candidate -like 'py -3.*') {
                $name, $prefix = $candidate -split ' '
                $prefix = @($prefix)
            }
            if (Test-Runs $name ($prefix + @('-I', '-c', $check))) {
                $found = $name
                break
            }
        }
        if (-not $found) {
            Write-Host 'Cela needs Python 3.12, 3.13 or 3.14, and none was found. If there is one, say where'
            Write-Host 'in this window, and install again: $env:CELA_PYTHON = ''C:\...\python.exe'''
            exit 1
        }

        Write-Host "Installing Cela $version"
        if (Test-Path -LiteralPath $own) {
            try { Remove-Item -LiteralPath $own -Recurse -Force }
            catch {
                Write-Host "What a cut install left in $own could not be deleted: close what uses it, and install again"
                exit 1
            }
        }
        $null = New-Item -ItemType Directory -Force -Path $own
        # Not by a path with *, which would read a [ of the folder's name as a pattern.
        Get-ChildItem -LiteralPath $root | Copy-Item -Destination $own -Recurse
        & $found @prefix -I -m venv (Join-Path $own '.venv')
        if ($LASTEXITCODE -ne 0) {
            Write-Host "The virtual environment could not be made, with status $LASTEXITCODE"
            exit 1
        }
        # How its Python finds Cela's code from any folder: by a path from site-packages up.
        [IO.File]::WriteAllText((Join-Path $own '.venv\Lib\site-packages\cela.pth'), "..\..\..`n")
    }

    & $venvPython -I -m base use
    if ($LASTEXITCODE -ne 0) {
        # It has said why.
        exit 1
    }

    # The owner's own PATH, read and written as it is kept, so that what it names by a variable
    # stays so. Nothing of it is taken away.
    $key = Get-Item 'HKCU:\Environment'
    $path = [string]$key.GetValue('Path', '', 'DoNotExpandEnvironmentNames')
    if (($path -split ';') -notcontains $program) {
        $joined = (@($path.TrimEnd(';'), $program) | Where-Object { $_ }) -join ';'
        Set-ItemProperty -Path 'HKCU:\Environment' -Name 'Path' -Value $joined -Type ExpandString
        # Taking away a variable there is not tells the open programs that PATH changed.
        [Environment]::SetEnvironmentVariable('CELA_PATH_CHANGED', $null, 'User')
        Write-Host 'A terminal or an editor that is open finds cela once it is opened again'
    }
    Write-Host 'cela page opens the page, where the connections are'
}
finally { $lock.Dispose() }
