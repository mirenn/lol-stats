param(
    [ValidateSet("T4", "L4", "A100", "H100", "none")]
    [string]$Gpu = "T4",
    [ValidateSet("quick", "colab_pro", "deep", "custom")]
    [string]$Preset = "colab_pro",
    [ValidateSet("Garen", "Ambessa", "KSante", "Aatrox", "Teemo", "Camille", "Darius", "Fiora", "Sett", "Mordekaiser")]
    [string]$BlueChamp = "Garen",
    [ValidateSet("Garen", "Ambessa", "KSante", "Aatrox", "Teemo", "Camille", "Darius", "Fiora", "Sett", "Mordekaiser")]
    [string]$RedChamp = "Ambessa",
    [string]$RedChamps = "",
    [string]$FocusChamp = "",
    [string]$ResumeBlueModel = "",
    [string]$ResumeRedDir = "",
    [switch]$ResumeSelfPlayOnly,
    [string]$ExcludeResumeReds = "",
    [double]$UniversalBlueStepMult = 0.0,
    [int]$NEnvs = 8,
    [string]$OutDir = "",
    [string]$BlueRunePreset = "",
    [string]$RedRunePreset = "",
    [string]$BlueSpell = "",
    [string]$RedSpell = "",
    [switch]$MountDrive,
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$ExtraArgs = @()
)

$ErrorActionPreference = "Stop"

$RepoRootWin = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$RepoRootWsl = (wsl -d Ubuntu -e wslpath -a $RepoRootWin).Trim()
if (-not $RepoRootWsl) {
    throw "Failed to resolve WSL path for $RepoRootWin"
}

$ScriptWsl = "$RepoRootWsl/research/scripts/run_on_colab.sh"
$CmdArgs = @($ScriptWsl, "--gpu", $Gpu, "--preset", $Preset, "--n-envs", "$NEnvs")

if ($OutDir) {
    $OutDirResolved = [System.IO.Path]::GetFullPath($OutDir)
    New-Item -ItemType Directory -Force -Path $OutDirResolved | Out-Null
    $OutDirWsl = (wsl -d Ubuntu -e wslpath -a $OutDirResolved).Trim()
    $CmdArgs += @("--out-dir", $OutDirWsl)
}

if ($ResumeBlueModel) {
    $BlueModelResolved = (Resolve-Path $ResumeBlueModel).Path
    $BlueModelWsl = (wsl -d Ubuntu -e wslpath -a $BlueModelResolved).Trim()
    $CmdArgs += @("--resume-blue-model", $BlueModelWsl)
}

if ($ResumeRedDir) {
    $RedDirResolved = (Resolve-Path $ResumeRedDir).Path
    $RedDirWsl = (wsl -d Ubuntu -e wslpath -a $RedDirResolved).Trim()
    $CmdArgs += @("--resume-red-dir", $RedDirWsl)
}

if ($MountDrive) {
    $CmdArgs += "--mount-drive"
}

if ($RedChamps) {
    $Forwarded = @("--blue-champ", $BlueChamp, "--red-champs", $RedChamps)
    if ($FocusChamp) { $Forwarded += @("--focus-champ", $FocusChamp) }
} else {
    $Forwarded = @("--blue-champ", $BlueChamp, "--red-champ", $RedChamp)
}
if ($BlueRunePreset) { $Forwarded += @("--blue-rune-preset", $BlueRunePreset) }
if ($RedRunePreset) { $Forwarded += @("--red-rune-preset", $RedRunePreset) }
if ($BlueSpell) { $Forwarded += @("--blue-spell", $BlueSpell) }
if ($RedSpell) { $Forwarded += @("--red-spell", $RedSpell) }
if ($UniversalBlueStepMult -gt 0.0) { $Forwarded += @("--universal-blue-step-mult", "$UniversalBlueStepMult") }
if ($ResumeSelfPlayOnly) { $Forwarded += "--resume-selfplay-only" }
if ($ExcludeResumeReds) { $Forwarded += @("--exclude-resume-reds", $ExcludeResumeReds) }
if ($ExtraArgs.Count -gt 0) {
    $Forwarded += $ExtraArgs
}

$CmdArgs += "--"
$CmdArgs += $Forwarded

$Escaped = $CmdArgs | ForEach-Object { "'" + ($_ -replace "'", "'\''") + "'" }
$BashCmd = "bash " + ($Escaped -join " ")

Write-Host "Running in WSL2 Ubuntu: $BashCmd"
wsl -d Ubuntu -e bash -lc $BashCmd
if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
}
