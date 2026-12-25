param(
    [string]$Project = "gen-lang-client-0142001892",
    [string]$Zone = "us-central1-a",
    [string]$MachineType = "c3-standard-22",
    [string]$MaxRunDuration = "2h",
    [int]$DiskSizeGb = 30,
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
    [int]$NEnvs = 0,
    [string]$OutDir = "",
    [string]$BlueRunePreset = "",
    [string]$RedRunePreset = "",
    [string]$BlueSpell = "",
    [string]$RedSpell = "",
    [int]$StepsPerStage = 0,
    [int]$SelfPlaySteps = -1,
    [int]$EvalEpisodes = 0,
    [double]$DecisionDt = 0.0,
    [int]$FrameStack = 0,
    [switch]$StandardVm,
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$ExtraArgs = @()
)

$ErrorActionPreference = "Stop"

# --- Locate gcloud CLI (supports PATH or default Windows SDK install path) ---
function Resolve-GcloudPath {
    $cmd = Get-Command gcloud -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    $candidates = @(
        "$env:LOCALAPPDATA\Google\Cloud SDK\google-cloud-sdk\bin\gcloud.cmd",
        "C:\Program Files (x86)\Google\Cloud SDK\google-cloud-sdk\bin\gcloud.cmd",
        "C:\Program Files\Google\Cloud SDK\google-cloud-sdk\bin\gcloud.cmd"
    )
    foreach ($c in $candidates) {
        if (Test-Path $c) { return $c }
    }
    throw "gcloud CLI not found. Install via 'winget install Google.CloudSDK' and run 'gcloud auth login'."
}

function Get-SpotHourlyUsdEstimate([string]$Mt) {
    # Approximate us-central1 Spot hourly USD pricing (for quick post-run cost summary)
    switch -Regex ($Mt) {
        "^c3-standard-22$"  { return 0.31 }
        "^c3-standard-8$"   { return 0.11 }
        "^c3-standard-4$"   { return 0.056 }
        "^n2-standard-32$"  { return 0.40 }
        "^n2-standard-16$"  { return 0.20 }
        "^n2-standard-8$"   { return 0.10 }
        "^e2-standard-16$"  { return 0.16 }
        "^e2-standard-8$"   { return 0.08 }
        "^c2d-standard-32$" { return 0.38 }
        "^c2d-standard-16$" { return 0.19 }
        default             { return 0.25 }
    }
}

function Get-DefaultNEnvs([string]$Mt) {
    if ($Mt -match "-(\d+)$") {
        $vcpus = [int]$Matches[1]
        if ($vcpus -ge 22) { return 16 }
        if ($vcpus -ge 16) { return 14 }
        if ($vcpus -ge 8)  { return 8 }
        return [Math]::Max(2, $vcpus - 1)
    }
    return 12
}

$Gcloud = Resolve-GcloudPath
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$RemoteScriptLocal = Join-Path $PSScriptRoot "scripts\gce_remote_job.sh"
if (-not (Test-Path $RemoteScriptLocal)) {
    throw "Missing remote job script: $RemoteScriptLocal"
}

if ($NEnvs -le 0) {
    $NEnvs = Get-DefaultNEnvs $MachineType
}

if (-not $OutDir) {
    $OutDir = Join-Path $PSScriptRoot "outputs\gce_spot"
}
$OutDirResolved = [System.IO.Path]::GetFullPath($OutDir)
New-Item -ItemType Directory -Force -Path $OutDirResolved | Out-Null

$Stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$VmName = "lol-rl-$Stamp"
$TmpDir = Join-Path ([System.IO.Path]::GetTempPath()) "lol_rl_gce_$Stamp"
New-Item -ItemType Directory -Force -Path $TmpDir | Out-Null

$SrcTar = Join-Path $TmpDir "lol_stats_src.tar.gz"
$CkptTar = Join-Path $TmpDir "resume_ckpts.tar.gz"
$OutTarLocal = Join-Path $TmpDir "rl_out.tar.gz"
$RemoteScriptUnix = Join-Path $TmpDir "gce_remote_job.sh"
$SshKeysMetaFile = Join-Path $TmpDir "ssh_keys.txt"

# Ensure a passphrase-free OpenSSH key exists for direct native ssh/scp (avoids Windows PuTTY/plink quirks)
$SshDir = Join-Path $env:USERPROFILE ".ssh"
New-Item -ItemType Directory -Force -Path $SshDir | Out-Null
$SshKeyPath = Join-Path $SshDir "google_compute_engine"
if (-not (Test-Path "$SshKeyPath.pub")) {
    $SshKeyPath = Join-Path $SshDir "lol_rl_gce_ed25519"
    if (-not (Test-Path "$SshKeyPath.pub")) {
        & ssh-keygen -t ed25519 -f $SshKeyPath -N '""' -q
        if ($LASTEXITCODE -ne 0) { throw "Failed to generate SSH key at $SshKeyPath" }
    }
}
$PubKeyText = (Get-Content -Raw -Path "$SshKeyPath.pub").Trim()
$SshUser = "lolrl"
[System.IO.File]::WriteAllText($SshKeysMetaFile, "${SshUser}:${PubKeyText}`n", (New-Object System.Text.UTF8Encoding($false)))

$SshCommonOpts = @(
    "-i", $SshKeyPath,
    "-o", "StrictHostKeyChecking=no",
    "-o", "UserKnownHostsFile=NUL",
    "-o", "BatchMode=yes",
    "-o", "ConnectTimeout=10",
    "-o", "LogLevel=ERROR"
)

# Convert remote script to LF line endings so bash on Ubuntu runs cleanly
$rawSh = (Get-Content -Raw -Path $RemoteScriptLocal) -replace "`r`n", "`n"
[System.IO.File]::WriteAllText($RemoteScriptUnix, $rawSh, (New-Object System.Text.UTF8Encoding($false)))

# Build candidate zones for automatic Spot stockout fallback within the same region
$Region = ($Zone -replace "-[a-z]$", "")
$CandidateZones = @($Zone)
foreach ($suffix in @("a", "b", "c", "f")) {
    $z = "$Region-$suffix"
    if ($CandidateZones -notcontains $z) {
        $CandidateZones += $z
    }
}

$VmCreated = $false
$ActiveZone = $Zone
$RunSw = [System.Diagnostics.Stopwatch]::StartNew()

try {
    Write-Host "[1/6] Checking gcloud authentication & project ($Project)..." -ForegroundColor Cyan
    $activeAcct = (& $Gcloud config get-value account 2>$null | Out-String).Trim()
    if (-not $activeAcct) {
        throw "No active gcloud account. Run 'gcloud auth login' first."
    }
    Write-Host "  Account: $activeAcct | Machine: $MachineType | Preset: $Preset | NEnvs: $NEnvs | MaxDuration: $MaxRunDuration"

    Write-Host "[2/6] Packaging local source tarball..." -ForegroundColor Cyan
    $TarItems = @("research/run_quick_rl.py", "research/toplane_sim", "collector/src")
    $CalibPath = Join-Path $RepoRoot "collector\data\matchups\matchup_calibration.json"
    if (Test-Path $CalibPath) {
        $TarItems += "collector/data/matchups/matchup_calibration.json"
    }
    Push-Location $RepoRoot
    try {
        & tar --exclude="__pycache__" --exclude="*.pyc" -czf $SrcTar @TarItems
        if ($LASTEXITCODE -ne 0) { throw "tar failed with exit code $LASTEXITCODE" }
    } finally {
        Pop-Location
    }

    $HasCkpt = $false
    $TrainArgs = @("--preset", $Preset, "--n-envs", "$NEnvs", "--blue-champ", $BlueChamp)
    if ($RedChamps) {
        $TrainArgs += @("--red-champs", $RedChamps)
        if ($FocusChamp) { $TrainArgs += @("--focus-champ", $FocusChamp) }
    } else {
        $TrainArgs += @("--red-champ", $RedChamp)
    }
    if ($BlueRunePreset) { $TrainArgs += @("--blue-rune-preset", $BlueRunePreset) }
    if ($RedRunePreset)  { $TrainArgs += @("--red-rune-preset", $RedRunePreset) }
    if ($BlueSpell)      { $TrainArgs += @("--blue-spell", $BlueSpell) }
    if ($RedSpell)       { $TrainArgs += @("--red-spell", $RedSpell) }
    if ($StepsPerStage -gt 0) { $TrainArgs += @("--steps-per-stage", "$StepsPerStage") }
    if ($SelfPlaySteps -ge 0) { $TrainArgs += @("--self-play-steps", "$SelfPlaySteps") }
    if ($EvalEpisodes -gt 0)  { $TrainArgs += @("--eval-episodes", "$EvalEpisodes") }
    if ($DecisionDt -gt 0.0)  { $TrainArgs += @("--decision-dt", "$DecisionDt") }
    if ($FrameStack -gt 0)    { $TrainArgs += @("--frame-stack", "$FrameStack") }
    if ($UniversalBlueStepMult -gt 0.0) { $TrainArgs += @("--universal-blue-step-mult", "$UniversalBlueStepMult") }
    if ($ResumeSelfPlayOnly)  { $TrainArgs += "--resume-selfplay-only" }
    if ($ExcludeResumeReds)   { $TrainArgs += @("--exclude-resume-reds", $ExcludeResumeReds) }

    if ($ResumeBlueModel -or $ResumeRedDir) {
        Write-Host "[2b/6] Packaging resume checkpoints..." -ForegroundColor Cyan
        $CkptStage = Join-Path $TmpDir "ckpts"
        New-Item -ItemType Directory -Force -Path $CkptStage | Out-Null
        if ($ResumeBlueModel) {
            $BlueResolved = (Resolve-Path $ResumeBlueModel).Path
            Copy-Item $BlueResolved (Join-Path $CkptStage "blue_model.zip")
            $TrainArgs += @("--resume-blue-model", "`$HOME/lol_rl_work/resume_ckpts/blue_model.zip")
        }
        if ($ResumeRedDir) {
            $RedResolved = (Resolve-Path $ResumeRedDir).Path
            $RedDst = Join-Path $CkptStage "red"
            New-Item -ItemType Directory -Force -Path $RedDst | Out-Null
            $ExcludedSet = @()
            if ($ExcludeResumeReds) {
                $ExcludedSet = $ExcludeResumeReds.Split(",") | ForEach-Object { $_.Trim().ToLowerInvariant() } | Where-Object { $_ }
            }
            Get-ChildItem -Path $RedResolved -Filter "*_model.zip" | ForEach-Object {
                $baseChamp = ($_.Name -replace "_model\.zip$", "").ToLowerInvariant()
                if ($ExcludedSet -contains $baseChamp) {
                    Write-Host "  Skipping excluded Red checkpoint: $($_.Name)" -ForegroundColor Yellow
                } else {
                    Copy-Item $_.FullName $RedDst
                }
            }
            $TrainArgs += @("--resume-red-dir", "`$HOME/lol_rl_work/resume_ckpts/red")
        }
        Push-Location $CkptStage
        try {
            & tar -czf $CkptTar .
            if ($LASTEXITCODE -ne 0) { throw "Checkpoint tar failed" }
        } finally {
            Pop-Location
        }
        $HasCkpt = $true
    }

    if ($ExtraArgs.Count -gt 0) {
        $TrainArgs += $ExtraArgs
    }

    Write-Host "[3/6] Creating GCE VM ($VmName, machine=$MachineType, Spot=$(-not $StandardVm), max-run=$MaxRunDuration)..." -ForegroundColor Cyan
    $CreatedOk = $false
    foreach ($TryZone in $CandidateZones) {
        $CreateArgs = @(
            "compute", "instances", "create", $VmName,
            "--project=$Project",
            "--zone=$TryZone",
            "--machine-type=$MachineType",
            "--image-family=ubuntu-2404-lts-amd64",
            "--image-project=ubuntu-os-cloud",
            "--boot-disk-size=${DiskSizeGb}GB",
            "--boot-disk-type=pd-balanced",
            "--boot-disk-auto-delete",
            "--max-run-duration=$MaxRunDuration",
            "--instance-termination-action=DELETE",
            "--metadata-from-file=ssh-keys=$SshKeysMetaFile",
            "--labels=app=lol-stats-rl,managed-by=run-on-gce"
        )
        if (-not $StandardVm) {
            $CreateArgs += "--provisioning-model=SPOT"
        }
        Write-Host "  Trying zone $TryZone..."
        & $Gcloud @CreateArgs
        if ($LASTEXITCODE -eq 0) {
            $ActiveZone = $TryZone
            $VmCreated = $true
            $CreatedOk = $true
            break
        }
        Write-Warning "  Zone $TryZone unavailable; trying next zone if any..."
    }
    if (-not $CreatedOk) {
        throw "Failed to provision $MachineType in zones: $($CandidateZones -join ', ')"
    }

    $VmIp = (& $Gcloud compute instances describe $VmName --project=$Project --zone=$ActiveZone --format="get(networkInterfaces[0].accessConfigs[0].natIP)" | Out-String).Trim()
    if (-not $VmIp) {
        throw "Could not determine external IP for $VmName."
    }

    Write-Host "[4/6] Waiting for SSH readiness on $VmName ($ActiveZone, ip=$VmIp)..." -ForegroundColor Cyan
    $SshReady = $false
    $LastSshErr = ""
    for ($i = 1; $i -le 24; $i++) {
        $probeOut = & ssh @SshCommonOpts "${SshUser}@${VmIp}" "mkdir -p ~/lol_rl_work && echo SSH_READY" 2>&1
        if ($LASTEXITCODE -eq 0) {
            $SshReady = $true
            break
        }
        $LastSshErr = ($probeOut | Out-String).Trim()
        Start-Sleep -Seconds 5
    }
    if (-not $SshReady) {
        throw "SSH did not become ready within 120s on $VmName ($VmIp). Last error: $LastSshErr"
    }

    Write-Host "[5/6] Uploading code & starting parallel training..." -ForegroundColor Cyan
    & scp @SshCommonOpts $SrcTar $RemoteScriptUnix "${SshUser}@${VmIp}:~/lol_rl_work/"
    if ($LASTEXITCODE -ne 0) { throw "Failed to upload source tarball" }

    if ($HasCkpt) {
        & scp @SshCommonOpts $CkptTar "${SshUser}@${VmIp}:~/lol_rl_work/"
        if ($LASTEXITCODE -ne 0) { throw "Failed to upload checkpoints" }
    }

    $EscapedArgs = ($TrainArgs | ForEach-Object {
        if ($_ -like '$HOME/*') {
            '"' + $_ + '"'
        } else {
            "'" + ($_ -replace "'", "'\''") + "'"
        }
    }) -join " "

    $RemoteCmd = "chmod +x ~/lol_rl_work/gce_remote_job.sh && bash ~/lol_rl_work/gce_remote_job.sh $EscapedArgs"
    Write-Host "  Remote cmd: $RemoteCmd"
    & ssh @SshCommonOpts -o "ServerAliveInterval=30" -o "ServerAliveCountMax=20" "${SshUser}@${VmIp}" $RemoteCmd
    $TrainExit = $LASTEXITCODE

    Write-Host "[6/6] Downloading training artifacts to $OutDirResolved..." -ForegroundColor Cyan
    & scp @SshCommonOpts "${SshUser}@${VmIp}:~/lol_rl_work/rl_out.tar.gz" $OutTarLocal
    if ($LASTEXITCODE -eq 0 -and (Test-Path $OutTarLocal)) {
        & tar -xzf $OutTarLocal -C $OutDirResolved
        Write-Host "  Saved outputs to: $OutDirResolved" -ForegroundColor Green
    } else {
        Write-Warning "Could not download rl_out.tar.gz (training may have exited before archiving)."
    }

    if ($TrainExit -ne 0) {
        throw "Remote training exited with non-zero code: $TrainExit"
    }
}
finally {
    $RunSw.Stop()
    if ($VmCreated) {
        Write-Host "[cleanup] Deleting Spot VM $VmName ($ActiveZone) to guarantee zero idle billing..." -ForegroundColor Yellow
        for ($attempt = 1; $attempt -le 3; $attempt++) {
            & $Gcloud compute instances delete $VmName `
                --project=$Project `
                --zone=$ActiveZone `
                --quiet
            if ($LASTEXITCODE -eq 0) {
                Write-Host "[cleanup] VM $VmName deleted cleanly." -ForegroundColor Green
                break
            }
            Start-Sleep -Seconds 3
        }
    }
    if (Test-Path $TmpDir) {
        Remove-Item -Recurse -Force $TmpDir -ErrorAction SilentlyContinue
    }

    $ElapsedSec = [Math]::Round($RunSw.Elapsed.TotalSeconds, 1)
    $ElapsedMin = [Math]::Round($RunSw.Elapsed.TotalMinutes, 2)
    $HourlyUsd = Get-SpotHourlyUsdEstimate $MachineType
    if ($StandardVm) { $HourlyUsd *= 3.0 }
    $EstUsd = [Math]::Round($HourlyUsd * ($RunSw.Elapsed.TotalHours), 4)
    $EstJpy = [Math]::Round($EstUsd * 155.0, 1)
    Write-Host ""
    Write-Host "=== GCE Run Summary ===" -ForegroundColor Cyan
    Write-Host "  Machine / Zone : $MachineType / $ActiveZone (Spot=$(-not $StandardVm))"
    Write-Host "  Total Wall Time: ${ElapsedSec}s (${ElapsedMin} min)"
    Write-Host "  Est. VM Cost   : ~`$$EstUsd USD (~JPY $EstJpy @ 155 JPY/USD)"
    Write-Host "  Output Dir     : $OutDirResolved"
}
