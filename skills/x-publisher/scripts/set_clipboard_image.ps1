param(
    [Parameter(Mandatory = $true)]
    [string]$ImagePath
)

$ErrorActionPreference = "Stop"

if (-not (Test-Path -LiteralPath $ImagePath)) {
    throw "Image file not found: $ImagePath"
}

$resolved = (Resolve-Path -LiteralPath $ImagePath).Path

# Clipboard image operations require STA apartment state in Windows PowerShell 5.1
if ([System.Threading.Thread]::CurrentThread.ApartmentState -ne 'STA') {
    $out = & powershell.exe -NoProfile -STA -ExecutionPolicy Bypass -File $PSCommandPath -ImagePath $resolved
    Write-Output $out
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    exit 0
}

Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing

$img = [System.Drawing.Image]::FromFile($resolved)
try {
    $w = $img.Width
    $h = $img.Height
    [System.Windows.Forms.Clipboard]::SetImage($img)
    $ok = [System.Windows.Forms.Clipboard]::ContainsImage()
    if (-not $ok) {
        throw "Clipboard::ContainsImage() returned False after SetImage"
    }
    Write-Output "CLIPBOARD_IMAGE_READY path=$resolved size=${w}x${h}"
}
finally {
    $img.Dispose()
}
