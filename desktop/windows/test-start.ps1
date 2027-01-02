# Installs the new browser on this machine, starts it, takes a picture of the screen and asks a
# page what it can play. Usage: test-start.ps1 <output folder of the build> <folder for results>
param([string]$Out, [string]$Results)
$ErrorActionPreference = "Stop"
New-Item -ItemType Directory -Force $Results | Out-Null

$install = Start-Process "$Out\mini_installer.exe" -ArgumentList "--do-not-launch-chrome" -Wait -PassThru
Write-Host "Installer exit code: $($install.ExitCode)"
$app = "$env:LOCALAPPDATA\Chromium\Application"
if ($install.ExitCode -ne 0 -or -not (Test-Path "$app\chrome.exe")) { throw "The browser was not installed." }
Write-Host "Installed version: $((Get-Item "$app\chrome.exe").VersionInfo.FileVersion)"

$page = "$env:RUNNER_TEMP\probe.html"
@'
<!doctype html><meta charset="utf-8"><title>Drystone probe</title>
<body style="font: 20px sans-serif"><pre id="result">working</pre>
<script>
(async () => {
  const video = document.createElement("video");
  const lines = {
    "User agent": navigator.userAgent,
    "H.264, canPlayType": video.canPlayType('video/mp4; codecs="avc1.42E01E"') || "no",
    "H.264, MediaSource": MediaSource.isTypeSupported('video/mp4; codecs="avc1.42E01E"'),
    "AAC, canPlayType": video.canPlayType('audio/mp4; codecs="mp4a.40.2"') || "no",
    "AAC, MediaSource": MediaSource.isTypeSupported('audio/mp4; codecs="mp4a.40.2"'),
    "WebGPU object": "gpu" in navigator,
  };
  lines["WebGPU adapter"] = navigator.gpu ? !!(await navigator.gpu.requestAdapter()) : false;
  result.textContent = Object.entries(lines).map(([k, v]) => k + ": " + v).join("\n");
})();
</script>
'@ | Set-Content $page -Encoding utf8
$url = ([Uri]$page).AbsoluteUri

$dom = "$Results\probe.txt"
Start-Process "$app\chrome.exe" -ArgumentList "--headless", "--dump-dom", "--virtual-time-budget=10000",
    "--user-data-dir=$env:RUNNER_TEMP\headless", $url -RedirectStandardOutput $dom -Wait
Get-Content $dom

$browser = Start-Process "$app\chrome.exe" -ArgumentList "--no-first-run", "--start-maximized",
    "--user-data-dir=$env:RUNNER_TEMP\window", $url -PassThru
Start-Sleep -Seconds 30
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
$area = [System.Windows.Forms.SystemInformation]::VirtualScreen
$picture = New-Object System.Drawing.Bitmap $area.Width, $area.Height
[System.Drawing.Graphics]::FromImage($picture).CopyFromScreen($area.Location, [System.Drawing.Point]::Empty, $area.Size)
$picture.Save("$Results\screen.png")
$browser.Refresh()
if ($browser.HasExited) { throw "The browser closed by itself, exit code $($browser.ExitCode)." }
Write-Host "Running, window title: $($browser.MainWindowTitle)"
Get-Process chrome | Where-Object { $_.Path -like "$app\*" } | Stop-Process -Force
