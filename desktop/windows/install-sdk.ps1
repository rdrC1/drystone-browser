# Installs the Windows SDK that this Chromium needs, which GitHub's machines do not have yet,
# with Microsoft's own installer. By running it the person or the build accepts its licence.
$ErrorActionPreference = "Stop"
$kits = "${env:ProgramFiles(x86)}\Windows Kits\10"
if ((Test-Path "$kits\Include\10.0.28000.0\um\Windows.h") -and (Test-Path "$kits\Debuggers\x64\dbghelp.dll")) {
    Write-Host "Windows SDK 10.0.28000 is installed already."
    exit 0
}
$setup = Join-Path $env:TEMP "winsdksetup.exe"
Invoke-WebRequest "https://go.microsoft.com/fwlink/?linkid=2389013" -OutFile $setup
$signature = Get-AuthenticodeSignature $setup
if ($signature.Status -ne "Valid" -or $signature.SignerCertificate.Subject -notmatch "O=Microsoft Corporation") {
    throw "The SDK installer is not signed by Microsoft."
}
$features = "OptionId.DesktopCPPx64", "OptionId.DesktopCPPx86", "OptionId.WindowsDesktopDebuggers",
    "OptionId.UWPCPP", "OptionId.SigningTools"
$process = Start-Process $setup -ArgumentList (@("/features") + $features + "/q", "/norestart", "/ceip", "off") -Wait -PassThru
if ($process.ExitCode -notin 0, 3010) { throw "The SDK installer failed with code $($process.ExitCode)." }
foreach ($file in "Include\10.0.28000.0\um\Windows.h", "Debuggers\x64\dbghelp.dll") {
    if (-not (Test-Path "$kits\$file")) { throw "Missing after installing: $file" }
}
Write-Host "Windows SDK 10.0.28000 installed."
