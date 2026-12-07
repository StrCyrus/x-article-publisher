param(
    [Parameter(Mandatory = $true)]
    [string]$FilePath,
    [switch]$AsBitmap
)

$ErrorActionPreference = "Stop"

if (-not (Test-Path -LiteralPath $FilePath)) {
    throw "Media file not found: $FilePath"
}

$resolved = (Resolve-Path -LiteralPath $FilePath).Path
$ext = [System.IO.Path]::GetExtension($resolved).ToLowerInvariant()

# Clipboard operations require STA apartment state in Windows PowerShell 5.1
if ([System.Threading.Thread]::CurrentThread.ApartmentState -ne 'STA') {
    $argList = @("-NoProfile", "-STA", "-ExecutionPolicy", "Bypass", "-File", $PSCommandPath, "-FilePath", $resolved)
    if ($AsBitmap) { $argList += "-AsBitmap" }
    $out = & powershell.exe @argList
    Write-Output $out
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    exit 0
}

Add-Type -AssemblyName System.Windows.Forms

if ($AsBitmap) {
    Add-Type -AssemblyName System.Drawing
    $img = [System.Drawing.Image]::FromFile($resolved)
    try {
        $w = $img.Width
        $h = $img.Height
        [System.Windows.Forms.Clipboard]::SetImage($img)
        if (-not [System.Windows.Forms.Clipboard]::ContainsImage()) {
            throw "Clipboard::ContainsImage() returned False"
        }
        Write-Output "CLIPBOARD_BITMAP_READY path=$resolved size=${w}x${h}"
    }
    finally {
        $img.Dispose()
    }
}
else {
    # SetFileDropList (CF_HDROP) preserves exact original bytes and works for BOTH
    # MP4/MOV videos (AmplifyVideo) and PNG/JPG/WEBP images (DraftTweetImage) in Chrome paste!
    $col = New-Object System.Collections.Specialized.StringCollection
    [void]$col.Add($resolved)
    [System.Windows.Forms.Clipboard]::SetFileDropList($col)
    if (-not [System.Windows.Forms.Clipboard]::ContainsFileDropList()) {
        throw "Clipboard::ContainsFileDropList() returned False"
    }
    $len = (Get-Item -LiteralPath $resolved).Length
    Write-Output "CLIPBOARD_FILE_READY path=$resolved ext=$ext bytes=$len"
}
