param([string]$JavaHome=$env:JAVA_HOME,[string]$AndroidHome=$env:ANDROID_HOME)
$ErrorActionPreference='Stop'
$homeFolder = if($env:GLASSES_HOME){$env:GLASSES_HOME}else{Join-Path $env:LOCALAPPDATA '离线眼镜实验'}
if(-not $JavaHome) {
    if(!(Get-Command -Name java.exe -CommandType Application -ErrorAction SilentlyContinue)){
        throw '请安装 JDK 17 或更新版，或用 -JavaHome 指定安装目录。'
    }
    # Windows PowerShell 5.1 会把 Java 输出在标准错误流的版本信息转为错误对象。
    $settings = & {
        $ErrorActionPreference='Continue'
        & java.exe -XshowSettings:properties -version 2>&1 | ForEach-Object { "$_" }
    }
    $JavaHome = [regex]::Match(($settings -join [Environment]::NewLine), 'java\.home\s*=\s*([^\r\n]+)').Groups[1].Value.Trim()
    if(!$JavaHome){throw '无法定位 JDK，请用 -JavaHome 指定安装目录。'}
}
if($AndroidHome -and (Test-Path "$AndroidHome\platforms\android-35\android.jar")) {
    $api = "$AndroidHome\platforms\android-35\android.jar"
    $build = "$AndroidHome\build-tools\35.0.0"
} else {
    $api = "$homeFolder\安卓工具\android-35\android.jar"
    $build = "$homeFolder\安卓工具\android-15"
}
$jdk = Join-Path $JavaHome 'bin'
if(!(Test-Path "$jdk\javac.exe") -or !(Test-Path $api) -or !(Test-Path "$build\lib\d8.jar")){
    throw '需要 JDK 17 或更新版、Android SDK 平台 35 与 Build Tools 35.0.0。可用参数指定工具目录。'
}
function Invoke-BuildStep {
    param([string]$Program,[string[]]$Parameters)
    & $Program @Parameters
    if ($LASTEXITCODE -ne 0) {throw "$Program 失败，退出码 $LASTEXITCODE"}
}
$source=Join-Path $PSScriptRoot 'app\src\main'
$job=Join-Path "$homeFolder\编译" ([guid]::NewGuid().ToString('N'))
[void][IO.Directory]::CreateDirectory("$job\classes")
[void][IO.Directory]::CreateDirectory("$job\dex")
$files = @(Get-ChildItem -LiteralPath "$source\java" -Filter *.java -Recurse | ForEach-Object {$_.FullName})
Invoke-BuildStep "$jdk\javac.exe" (@('-encoding','UTF-8','-source','8','-target','8','-Xlint:-options','-bootclasspath',"$build\core-lambda-stubs.jar;$api",'-d',"$job\classes")+$files)
Invoke-BuildStep "$jdk\jar.exe" @('cf',"$job\classes.jar",'-C',"$job\classes",'.')
Invoke-BuildStep "$jdk\java.exe" @('-Xmx512m','-cp',"$build\lib\d8.jar",'com.android.tools.r8.D8','--min-api','21','--lib',$api,'--output',"$job\dex","$job\classes.jar")
Copy-Item -LiteralPath $api -Destination "$job\android.jar"
Copy-Item -LiteralPath "$source\AndroidManifest.xml" -Destination "$job\AndroidManifest.xml"

Copy-Item -LiteralPath "$source\assets" -Destination "$job\assets" -Recurse
Copy-Item -LiteralPath "$source\res" -Destination "$job\res" -Recurse
Push-Location -LiteralPath $job
try {
    Invoke-BuildStep "$build\aapt2.exe" @('compile','--dir','res','-o','res.zip')
    Invoke-BuildStep "$build\aapt2.exe" @('link','-A','assets','--manifest','AndroidManifest.xml','-I','android.jar','-o','app.apk','res.zip')
} finally { Pop-Location }
Invoke-BuildStep "$jdk\jar.exe" @('uf',"$job\app.apk",'-C',"$job\dex",'classes.dex')
Invoke-BuildStep "$build\zipalign.exe" @('-f','4',"$job\app.apk","$job\aligned.apk")
$key = Join-Path $homeFolder '课程调试签名.jks'
if(!(Test-Path $key)){
    Invoke-BuildStep "$jdk\keytool.exe" @('-genkeypair','-keystore',$key,'-storetype','JKS','-alias','course','-storepass','android','-keypass','android','-dname','CN=Offline Vision Course Demo','-keyalg','RSA','-keysize','2048','-validity','3650')
}
$signer="$build\lib\apksigner.jar"
Invoke-BuildStep "$jdk\java.exe" @('-jar',$signer,'sign','--v1-signing-enabled','true','--v2-signing-enabled','true','--ks',$key,'--ks-pass','pass:android','--key-pass','pass:android','--out',"$job\signed.apk","$job\aligned.apk")
Invoke-BuildStep "$jdk\java.exe" @('-jar',$signer,'verify','--verbose',"$job\signed.apk")
Push-Location -LiteralPath $job
try {
    Invoke-BuildStep "$build\aapt.exe" @('dump','badging','signed.apk')
    Invoke-BuildStep "$build\zipalign.exe" @('-c','4','signed.apk')
} finally { Pop-Location }
Copy-Item -LiteralPath "$job\signed.apk" -Destination "$PSScriptRoot\近景助手.apk" -Force
Get-FileHash -LiteralPath "$PSScriptRoot\近景助手.apk" | Format-List
