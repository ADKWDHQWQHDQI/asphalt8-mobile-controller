$ErrorActionPreference = "Stop"

$appDir = $PSScriptRoot
$repoRoot = Split-Path -Parent $appDir
$distDir = Join-Path $repoRoot "dist"
$buildDir = Join-Path $appDir "build"
New-Item -ItemType Directory -Force -Path $distDir, $buildDir | Out-Null

# Auto-detect Android SDK
$sdkCandidates = @($env:ANDROID_HOME, $env:ANDROID_SDK_ROOT, "$env:LOCALAPPDATA\Android\Sdk") | Where-Object { $_ -and (Test-Path $_) }
$sdk = $sdkCandidates | Select-Object -First 1
if (-not $sdk) {
    throw "Android SDK not found. Set ANDROID_HOME or install Android SDK in $env:LOCALAPPDATA\Android\Sdk"
}

# Pick newest installed build-tools & platform
$btDir = Get-ChildItem (Join-Path $sdk "build-tools") -Directory -ErrorAction SilentlyContinue | Sort-Object Name -Descending | Select-Object -First 1
if (-not $btDir) { throw "No Android build-tools found under $sdk\build-tools" }
$bt = $btDir.FullName

$platDir = Get-ChildItem (Join-Path $sdk "platforms") -Directory -Filter "android-*" -ErrorAction SilentlyContinue |
    Sort-Object { [int]($_.Name -replace '[^0-9]', '') } -Descending | Select-Object -First 1
if (-not $platDir) { throw "No Android platform jar found under $sdk\platforms" }
$androidJar = Join-Path $platDir.FullName "android.jar"

# Auto-detect JDK 11+ (JAVA_HOME -> PATH -> Android Studio JBR -> Gradle/standard JDK folders)
$jdkBin = $null
$javacCmd = Get-Command javac.exe -ErrorAction SilentlyContinue
if ($env:JAVA_HOME -and (Test-Path (Join-Path $env:JAVA_HOME "bin\javac.exe"))) {
    $jdkBin = Join-Path $env:JAVA_HOME "bin"
} elseif ($javacCmd) {
    $jdkBin = Split-Path -Parent $javacCmd.Source
} else {
    $searchRoots = @(
        "C:\Program Files\Android\Android Studio\jbr",
        "$env:LOCALAPPDATA\Programs\Android Studio\jbr",
        "$env:USERPROFILE\.gradle\jdks",
        "C:\Program Files\Eclipse Adoptium",
        "C:\Program Files\Microsoft",
        "C:\Program Files\Java"
    )
    foreach ($root in $searchRoots) {
        if (Test-Path $root) {
            $found = Get-ChildItem $root -Recurse -Depth 3 -Filter "javac.exe" -ErrorAction SilentlyContinue | Select-Object -First 1
            if ($found) { $jdkBin = Split-Path -Parent $found.FullName; break }
        }
    }
}
if (-not $jdkBin) {
    throw "JDK not found. Install OpenJDK 17+ or set JAVA_HOME."
}

Write-Host "Using SDK: $sdk | build-tools: $($btDir.Name) | platform: $($platDir.Name) | JDK: $jdkBin" -ForegroundColor Gray

$aapt2 = Join-Path $bt "aapt2.exe"
$d8 = Join-Path $bt "d8.bat"
$zipalign = Join-Path $bt "zipalign.exe"
$apksigner = Join-Path $bt "apksigner.bat"
$javac = Join-Path $jdkBin "javac.exe"
$keytool = Join-Path $jdkBin "keytool.exe"

foreach ($req in @($aapt2, $d8, $zipalign, $apksigner, $androidJar, $javac, $keytool)) {
    if (-not (Test-Path $req)) { throw "Missing build tool: $req" }
}

$env:JAVA_HOME = Split-Path -Parent $jdkBin
$env:PATH = "$jdkBin;$env:PATH"

$resZip = Join-Path $buildDir "res.zip"
$baseApk = Join-Path $buildDir "base.apk"
$alignedApk = Join-Path $buildDir "aligned.apk"
$finalApk = Join-Path $distDir "Asphalt8Controller.apk"
$genDir = Join-Path $buildDir "gen"
$clsDir = Join-Path $buildDir "classes"
$dexDir = Join-Path $buildDir "dex"
$keystore = Join-Path $buildDir "debug.keystore"

Remove-Item -Recurse -Force $genDir, $clsDir, $dexDir -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force -Path $genDir, $clsDir, $dexDir | Out-Null

Write-Host "[1/5] Compiling resources with aapt2..." -ForegroundColor Cyan
& $aapt2 compile --dir (Join-Path $appDir "res") -o $resZip
if ($LASTEXITCODE -ne 0) { throw "aapt2 compile failed" }

& $aapt2 link -o $baseApk `
    -I $androidJar `
    --manifest (Join-Path $appDir "AndroidManifest.xml") `
    --java $genDir `
    --auto-add-overlay `
    $resZip
if ($LASTEXITCODE -ne 0) { throw "aapt2 link failed" }

Write-Host "[2/5] Compiling Java sources with javac..." -ForegroundColor Cyan
$javaFiles = @(Get-ChildItem (Join-Path $appDir "src") -Recurse -Filter "*.java" | Select-Object -ExpandProperty FullName) +
             @(Get-ChildItem $genDir -Recurse -Filter "*.java" | Select-Object -ExpandProperty FullName)
& $javac --release 11 -classpath $androidJar -d $clsDir @javaFiles
if ($LASTEXITCODE -ne 0) { throw "javac failed" }

Write-Host "[3/5] Converting classes to DEX with d8..." -ForegroundColor Cyan
$classFiles = Get-ChildItem $clsDir -Recurse -Filter "*.class" | Select-Object -ExpandProperty FullName
& $d8 --min-api 26 --lib $androidJar --output $dexDir @classFiles
if ($LASTEXITCODE -ne 0) { throw "d8 failed" }

Write-Host "[4/5] Packaging and aligning APK..." -ForegroundColor Cyan
python -c "
import zipfile, pathlib
with zipfile.ZipFile(r'$baseApk', 'a', compression=zipfile.ZIP_DEFLATED) as zf:
    dex = pathlib.Path(r'$dexDir') / 'classes.dex'
    zf.write(dex, 'classes.dex')
"
& $zipalign -f -p 4 $baseApk $alignedApk
if ($LASTEXITCODE -ne 0) { throw "zipalign failed" }

if (-not (Test-Path $keystore)) {
    & $keytool -genkeypair -v -keystore $keystore -storepass android -alias androiddebugkey -keypass android -keyalg RSA -keysize 2048 -validity 10000 -dname "CN=Asphalt8Controller,O=Local,C=US" | Out-Null
}

Write-Host "[5/5] Signing APK..." -ForegroundColor Cyan
& $apksigner sign --ks $keystore --ks-pass pass:android --key-pass pass:android --out $finalApk $alignedApk
if ($LASTEXITCODE -ne 0) { throw "apksigner failed" }

Write-Host "Built APK successfully: $finalApk" -ForegroundColor Green
