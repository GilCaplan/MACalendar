# MACalendar installer for Windows, stage one. NEVER RUN ON A REAL PC YET.
#
# In PowerShell:
#
#   irm https://raw.githubusercontent.com/GilCaplan/MACalendar/main/install/install-macalendar-windows.ps1 | iex
#
# It installs Git and uv with winget (built into Windows 10/11), fetches
# MACalendar into %USERPROFILE%\MACalendar if it is not there yet, and hands
# over to install\install.py, run by a Python 3.12 that uv brings (whatever
# Python is already here is left alone). That asks its questions and does the
# rest. Safe to run again.
#
# $env:MACALENDAR_HOME puts everything elsewhere. Arguments go to install.py.

function Install-MACalendar {
    $ErrorActionPreference = "Stop"
    $Root = if ($env:MACALENDAR_HOME) { $env:MACALENDAR_HOME } else { Join-Path $HOME "MACalendar" }
    $RepoUrl = "https://github.com/GilCaplan/MACalendar.git"
    $env:PYTHONUTF8 = "1"

    Write-Host "`n> MACalendar installer: Windows, into $Root" -ForegroundColor Cyan
    if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
        throw "winget is missing. Install 'App Installer' from the Microsoft Store, then run this again."
    }
    foreach ($Need in @(@("git", "Git.Git"), @("uv", "astral-sh.uv"))) {
        if (Get-Command $Need[0] -ErrorAction SilentlyContinue) { continue }
        Write-Host "`n> Installing $($Need[0])" -ForegroundColor Cyan
        winget install -e --id $Need[1] --source winget --accept-source-agreements --accept-package-agreements
        $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" +
                    [Environment]::GetEnvironmentVariable("Path", "User")
        if (-not (Get-Command $Need[0] -ErrorAction SilentlyContinue)) {
            throw "$($Need[0]) could not be installed. See what winget says above, then run this again."
        }
    }

    # The code, fetched once. An EXISTING copy is left for install.py to ask
    # about, and the NEWEST install.py must ask, not the old copy's: fetch it
    # (your files stay as they are); offline, the one you have. cmd's redirect
    # keeps the bytes exactly (PowerShell's would re-encode them).
    New-Item -ItemType Directory -Force -Path $Root | Out-Null
    $Repo = Join-Path $Root "MACalendar"
    $Installer = Join-Path $Repo "install\install.py"
    if (Test-Path (Join-Path $Repo ".git")) {
        $Tmp = Join-Path $env:TEMP "macalendar-install.py"
        cmd /c "git -C `"$Repo`" fetch --quiet --depth 1 origin 2>nul && git -C `"$Repo`" show FETCH_HEAD:install/install.py > `"$Tmp`""
        if ($LASTEXITCODE -eq 0) { $Installer = $Tmp }
    } else {
        git clone --depth 1 $RepoUrl $Repo
        if ($LASTEXITCODE -ne 0) { throw "The code could not be downloaded. Check the internet connection, then run this again." }
    }

    # From a downloaded FILE (not irm | iex), its path goes along so the
    # installer can offer to delete it at the end.
    $More = @("--root", $Root)
    if ($PSCommandPath -and (Select-String -Quiet -SimpleMatch '"--installer-file"' $Installer)) {
        $More += @("--installer-file", $PSCommandPath)     # an old installer would stop on it
    }
    uv run --no-project --managed-python --python 3.12 $Installer @More @args
    if ($LASTEXITCODE -ne 0) { throw "Not finished: see above." }
}

$Failed = 0
try { Install-MACalendar @args } catch { $Failed = 1; Write-Host "`nx $_" -ForegroundColor Red }
# `irm | iex` runs inside the person's own window, which must stay: no `exit`
# there. A file run from Explorer gets a window of its own: hold it open.
if ($PSCommandPath) {
    if ($args -notcontains "--yes") { Read-Host "Press Enter to close this window" | Out-Null }
    exit $Failed
}
