param(
    [switch]$CopyInsteadOfLink
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$SkillSrc = Join-Path $RepoRoot "skills\x-publisher"

if (-not (Test-Path $SkillSrc)) {
    throw "Skill directory not found: $SkillSrc"
}

$TargetRoots = @(
    (Join-Path $HOME ".agents\skills"),
    (Join-Path $HOME ".gemini\config\skills")
)

foreach ($extra in @(".codex\skills", ".claude\skills")) {
    $parentDir = Split-Path -Parent (Join-Path $HOME $extra)
    if (Test-Path $parentDir) {
        $TargetRoots += (Join-Path $HOME $extra)
    }
}

foreach ($root in $TargetRoots) {
    New-Item -ItemType Directory -Force -Path $root | Out-Null
    $dest = Join-Path $root "x-publisher"
    if (Test-Path -LiteralPath $dest) {
        $item = Get-Item -LiteralPath $dest -Force
        if ($item.Attributes -band [System.IO.FileAttributes]::ReparsePoint) {
            $item.Delete()
        } else {
            $backup = "${dest}.bak_$(Get-Date -Format 'yyyyMMddHHmmss')"
            Move-Item -LiteralPath $dest -Destination $backup -Force
            Write-Output "Backed up existing directory: $dest -> $backup"
        }
    }
    if ($CopyInsteadOfLink) {
        Copy-Item -LiteralPath $SkillSrc -Destination $dest -Recurse -Force
        Write-Output "[COPIED] x-publisher -> $dest"
    } else {
        New-Item -ItemType Junction -Path $dest -Target $SkillSrc | Out-Null
        Write-Output "[LINKED] x-publisher -> $dest"
    }
}

Write-Output "Installed x-publisher skill successfully!"
