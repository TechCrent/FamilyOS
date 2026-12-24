# Makes the Android release signing key for the family app and the FamilyAI app (FamilyAI stage 3, part 3A).
# Run it yourself, in your own PowerShell window. It asks for a password and never shows it.
# AI agents must not run this script or open what it writes (AGENTS.md: no agent touches secrets files).
#
#   powershell -ExecutionPolicy Bypass -File deploy\android\make-release-key.ps1
#
# It writes two files, both outside the project folder:
#   C:\Users\<you>\keys\family-release.jks          the key; back it up, losing it means no more app updates
#   C:\Users\<you>\keys\family-signing.properties   where the builds find the key and its password

$ErrorActionPreference = "Stop"
$folder = Join-Path $env:USERPROFILE "keys"
$keystore = Join-Path $folder "family-release.jks"
$props = Join-Path $folder "family-signing.properties"

$keytool = "C:\Program Files\Android\Android Studio\jbr\bin\keytool.exe"
if (-not (Test-Path $keytool)) { $keytool = (Get-Command keytool -ErrorAction Stop).Source }

if (Test-Path $keystore) {
    Write-Host "A key already exists at $keystore. Nothing was changed." -ForegroundColor Yellow
    Write-Host "Making a new one would stop updates to apps signed with the old one. Move it away first if you really mean to."
    exit 1
}
New-Item -ItemType Directory -Force -Path $folder | Out-Null

function Read-Password([string]$prompt) {
    $secure = Read-Host -Prompt $prompt -AsSecureString
    $ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
    try { return [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr) }
    finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr) }
}

while ($true) {
    $pass = Read-Password "Choose a password for the key (at least 12 characters; letters, numbers and symbols, no spaces)"
    if ($pass.Length -lt 12) { Write-Host "Too short. Try again." -ForegroundColor Yellow; continue }
    if ($pass -match '[^\x21-\x7E]') { Write-Host "Use only plain letters, numbers and symbols (no spaces or accents)." -ForegroundColor Yellow; continue }
    $again = Read-Password "Type it again"
    if ($pass -ne $again) { Write-Host "They didn't match. Try again." -ForegroundColor Yellow; continue }
    break
}

# The password reaches keytool through this window's environment only, never on the command line.
$env:FOS_RELEASE_KEY_PASS = $pass
try {
    & $keytool -genkeypair -keystore $keystore -storetype PKCS12 -alias family -keyalg RSA -keysize 4096 `
        -validity 10000 -dname "CN=FamilyOS" `
        -storepass:env FOS_RELEASE_KEY_PASS -keypass:env FOS_RELEASE_KEY_PASS
    if ($LASTEXITCODE -ne 0) { throw "keytool failed (exit $LASTEXITCODE)." }
}
finally {
    Remove-Item Env:\FOS_RELEASE_KEY_PASS -ErrorAction SilentlyContinue
}

$lines = @(
    "storeFile=$($keystore -replace '\\', '/')",
    "storePassword=$pass",
    "keyAlias=family",
    "keyPassword=$pass"
)
[IO.File]::WriteAllLines($props, $lines, [Text.Encoding]::ASCII)
$pass = $null; $again = $null

Write-Host ""
Write-Host "Done." -ForegroundColor Green
Write-Host "  Key:      $keystore"
Write-Host "  Settings: $props"
Write-Host ""
Write-Host "Now copy family-release.jks and its password somewhere safe (a password manager or a USB stick)."
Write-Host "Point the release builds at the settings file (docs/setup.md). Never commit the key or the settings file."
