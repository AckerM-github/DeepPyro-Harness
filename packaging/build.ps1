#Requires -Version 5.1
<#
.SYNOPSIS
    Build a frozen DeepPyro Harness executable with PyInstaller.

.DESCRIPTION
    One script, two products:

      tui      dpyro.exe          console exe, the Textual interface (default).
      desktop  dpyro-desktop.exe  windowed exe, the pywebview window around the
                                  same React bundle the web UI serves.

    Build inputs (hiddenimports + datas) are generated from the shipped bundle
    data by packaging/hiddenimports.py, so the frozen plugin module list can
    never drift from src/deeppyro/bundles/core/bundle.toml.  The desktop product
    additionally carries the built SPA (src/deeppyro/web/ui/static) and, when
    installed, the webview/pythonnet data and binaries.

    onedir is the default and the recommended shape. onefile works too, but it
    extracts the whole payload (including the tz database) to a temp directory on
    every start.

    Never build -Product tui with --windowed/--noconsole: the TUI and the
    --internal-* child-process protocols need a real console handle.  -Product
    desktop is the opposite: it is windowed on purpose (console=False in its
    spec) and is self-tested through the windowless --probe mode.

.PARAMETER Product
    tui (default) or desktop.

.PARAMETER Mode
    onedir (default) or onefile.

.PARAMETER Clean
    Pass --clean to PyInstaller (drop its analysis cache).

.PARAMETER IncludePlugins
    Also freeze plugin packages found under $DEEPPYRO_PLUGINS_DIR (default
    ~/.dpro/plugins). Off by default: the executable is built once and plugins
    are installed into a user directory afterwards.

.PARAMETER DryRun
    Print the generated build inputs and stop. Works offline and without
    PyInstaller installed.

.PARAMETER SkipSelfTest
    Skip the post-build smoke test.

.PARAMETER StrictSelfTest
    Treat a failed headless turn as a build failure (a turn needs a configured
    provider, so this is off by default; tui only).

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File packaging\build.ps1 -DryRun

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File packaging\build.ps1 -DryRun -Product desktop

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File packaging\build.ps1 -Product desktop
#>
[CmdletBinding()]
param(
    [ValidateSet("tui", "desktop")]
    [string]$Product = "tui",
    [ValidateSet("onedir", "onefile")]
    [string]$Mode = "onedir",
    [switch]$Clean,
    [switch]$IncludePlugins,
    [switch]$DryRun,
    [switch]$SkipSelfTest,
    [switch]$StrictSelfTest,
    [string]$HeadlessPrompt = "reply with the single word OK",
    [string]$Python = "",
    [string]$DistDir = ""
)

$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
if (-not $Python) { $Python = Join-Path $repo ".venv\Scripts\python.exe" }
if (-not (Test-Path $Python)) { throw "python not found: $Python (pass -Python <path>)" }

$desktop = $Product -eq "desktop"
$productName = if ($desktop) { "dpyro-desktop" } else { "dpyro" }
$specFile = if ($desktop) { "packaging\deeppyro-desktop.spec" } else { "packaging\deeppyro.spec" }
$workName = if ($desktop) { "packaging-desktop" } else { "packaging" }
if (-not $DistDir) { $DistDir = Join-Path $repo "dist\$workName" }

# The spec reads these; freezing plugin code stays opt-in.
$env:DEEPPYRO_FREEZE_MODE = $Mode
$env:DEEPPYRO_FREEZE_NAME = $productName
$env:DEEPPYRO_FREEZE_PLUGINS = if ($IncludePlugins) { "1" } else { "0" }
if (-not $IncludePlugins) { Remove-Item Env:\DEEPPYRO_PLUGINS_DIR -ErrorAction SilentlyContinue }

$generator = "import sys; sys.path.insert(0, r'$repo\packaging'); import hiddenimports as g; print(g.summary(include_plugins=$($IncludePlugins.IsPresent), product='$Product'))"

Write-Host "== generated build inputs ($Product, $Mode) =="
& $Python -c $generator
if ($LASTEXITCODE -ne 0) { throw "hiddenimports generator failed" }

$probe = "import importlib.util, sys; sys.exit(0 if importlib.util.find_spec('PyInstaller') else 1)"
& $Python -c $probe
$hasPyInstaller = ($LASTEXITCODE -eq 0)
if (-not $hasPyInstaller) {
    Write-Warning "PyInstaller is not installed in $Python"
    Write-Warning "The inputs above are complete; install it (needs network) with:"
    Write-Warning "    & '$Python' -m pip install pyinstaller"
    if ($DryRun) { Write-Host "dry run: inputs validated, nothing to build"; exit 0 }
    throw "PyInstaller missing; install it or re-run with -DryRun for an offline check"
}

if ($DryRun) { Write-Host "dry run: stopping before PyInstaller"; exit 0 }
Push-Location $repo
try {
    $pyArgs = @("-m", "PyInstaller", "--noconfirm")
    if ($Clean) { $pyArgs += "--clean" }
    $pyArgs += @("--distpath", $DistDir, "--workpath", (Join-Path $repo "build\$workName"), $specFile)

    Write-Host "== build =="
    & $Python @pyArgs
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed with exit code $LASTEXITCODE" }

    $exe = if ($Mode -eq "onefile") { Join-Path $DistDir "$productName.exe" } else { Join-Path $DistDir "$productName\$productName.exe" }
    if (-not (Test-Path $exe)) { throw "expected executable missing: $exe" }
    Write-Host "built: $exe"

    if ($Mode -eq "onedir") {
        $internal = Join-Path $DistDir "$productName\_internal"
        $required = @(
            "bundles\core\bundle.toml",
            "certifi\cacert.pem",
            "tzdata\zoneinfo",
            "deeppyro\tui\theme.tcss"
        )
        # server.py resolves STATIC_DIR/ASSET_DIR next to itself: package-relative.
        if ($desktop) {
            $required += @("deeppyro\web\ui\static\index.html", "deeppyro\web\ui\assets")
        }
        foreach ($item in $required) {
            $path = Join-Path $internal $item
            if (-not (Test-Path $path)) { throw "bundled data missing: $path" }
        }
        Write-Host "bundled data: $($required.Count) required entries present"
    }

    if ($SkipSelfTest) { Write-Host "self-test skipped (-SkipSelfTest)"; exit 0 }

    Write-Host "== self-test =="
    $failures = [System.Collections.Generic.List[string]]::new()

    # PowerShell 5.1 turns a native program's stderr into a terminating
    # NativeCommandError while $ErrorActionPreference is Stop.  These checks
    # deliberately provoke stderr (argparse rejects unknown flags), so capture
    # both streams through temp files instead of `2>&1`.
    function Invoke-CapturedExe {
        param(
            [Parameter(Mandatory)][string]$Path,
            [Parameter(Mandatory)][string[]]$Arguments
        )
        $outFile = [System.IO.Path]::GetTempFileName()
        $errFile = [System.IO.Path]::GetTempFileName()
        try {
            $proc = Start-Process -FilePath $Path -ArgumentList $Arguments -Wait -PassThru `
                -RedirectStandardOutput $outFile -RedirectStandardError $errFile
            $stdout = if (Test-Path $outFile) { @(Get-Content $outFile) } else { @() }
            $stderr = if (Test-Path $errFile) { (@(Get-Content $errFile)) -join " | " } else { "" }
            return [pscustomobject]@{ ExitCode = $proc.ExitCode; StdOut = $stdout; StdErr = $stderr }
        }
        finally {
            Remove-Item $outFile, $errFile -ErrorAction SilentlyContinue
        }
    }

    if ($desktop) {
        # --probe boots the loopback host without a window and exits 0: it proves
        # the frozen windowed exe can start its backend.  A windowed (console=False)
        # exe owns no console, so PowerShell must redirect its stdio to temp files
        # and wait on the process explicitly; `& $exe` would return before it runs.
        $probeOut = Join-Path ([System.IO.Path]::GetTempPath()) ("dpyro-probe-" + [guid]::NewGuid().ToString("N") + ".out")
        $probeErr = "$probeOut.err"
        try {
            $proc = Start-Process -FilePath $exe -ArgumentList @("--probe") -Wait -PassThru `
                -RedirectStandardOutput $probeOut -RedirectStandardError $probeErr
            $probeExit = $proc.ExitCode
            $errText = if (Test-Path $probeErr) { (Get-Content $probeErr) -join " | " } else { "" }
            if ($probeExit -ne 0) {
                $failures.Add("--probe exited ${probeExit}: $errText")
            }
            else {
                $probeLines = if (Test-Path $probeOut) { @(Get-Content $probeOut) } else { @() }
                $urlLines = @($probeLines | Where-Object { "$_" -match '^URL: http://127\.0\.0\.1:\d+/\?token=' })
                if ($urlLines.Count -eq 0) {
                    $tail = ($probeLines | Select-Object -Last 3) -join " | "
                    $failures.Add("--probe printed no URL line: $tail $errText")
                }
                else { Write-Host "  --probe        : $($urlLines[0])" }
            }
        }
        finally {
            Remove-Item $probeOut, $probeErr -ErrorAction SilentlyContinue
        }
    }
    else {
        $versionCall = Invoke-CapturedExe -Path $exe -Arguments @("--version")
        $version = ($versionCall.StdOut -join " ")
        if ($versionCall.ExitCode -ne 0) { $failures.Add("--version exited $($versionCall.ExitCode): $($versionCall.StdErr)") }
        elseif ($version -notmatch "deeppyro-harness") { $failures.Add("--version printed: $version") }
        else { Write-Host "  --version      : $version" }

        $pluginCall = Invoke-CapturedExe -Path $exe -Arguments @("plugin", "list")
        if ($pluginCall.ExitCode -ne 0) { $failures.Add("plugin list exited $($pluginCall.ExitCode): $($pluginCall.StdErr)") }
        else { Write-Host "  plugin list    : ok" }

        # Proves the sandbox self-call survived freezing: the runner's own argparse
        # rejects an unknown flag with 127 instead of the TUI swallowing it.
        $sandboxCall = Invoke-CapturedExe -Path $exe -Arguments @("--internal-sandbox-runner", "--bogus")
        if ($sandboxCall.ExitCode -ne 127) { $failures.Add("internal sandbox dispatch exited $($sandboxCall.ExitCode) (expected 127): $($sandboxCall.StdErr)") }
        else { Write-Host "  internal flags : ok" }

        # A real turn needs a configured provider; report it, fail only when strict.
        $turnCall = Invoke-CapturedExe -Path $exe -Arguments @("--headless", "--max-steps", "1", $HeadlessPrompt)
        $turnExit = $turnCall.ExitCode
        if ($turnExit -ne 0) {
            $tail = (@($turnCall.StdOut) + @($turnCall.StdErr -split " \| ")) | Select-Object -Last 3
            $tail = $tail -join " | "
            if ($StrictSelfTest) { $failures.Add("headless turn exited ${turnExit}: $tail") }
            else { Write-Warning "headless turn exited ${turnExit} (provider not configured?): $tail" }
        }
        else { Write-Host "  headless turn  : ok" }
    }

    if ($failures.Count -gt 0) { throw ("self-test failed: " + ($failures -join "; ")) }
    Write-Host "self-test passed"
}
finally {
    Pop-Location
}
