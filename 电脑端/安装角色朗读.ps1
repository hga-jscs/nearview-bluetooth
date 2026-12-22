param([switch]$Cpu, [string]$SourceArchive, [switch]$CheckOnly)
$ErrorActionPreference = 'Stop'
$env:PYTHONUTF8 = '1'
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:UV_HTTP_TIMEOUT = '240'
$store = if ($env:GLASSES_HOME) { $env:GLASSES_HOME } else { Join-Path $env:LOCALAPPDATA '离线眼镜实验' }
$folder = Join-Path $store '角色朗读\环境'
$python = Join-Path $folder 'Scripts\python.exe'
function Invoke-VoiceSetup {
    param([string]$Program, [string[]]$Parameters)
    & $Program @Parameters
    if ($LASTEXITCODE -ne 0) { throw "角色朗读安装或校验失败，详见上方输出。" }
}
Push-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
try {
    if (-not $CheckOnly) {
        $uv = (Get-Command -Name 'uv.exe' -CommandType Application).Source
        if (-not (Test-Path -LiteralPath $python)) {
            if (Test-Path -LiteralPath $folder) { throw "角色环境缺少解释器，请先检查 $folder" }
            Invoke-VoiceSetup $uv @('venv','--python','3.11',$folder)
        }
        $target = if ($Cpu) { 'cpu' } else { 'cu126' }
        $install = @('pip','install','--python',$python,'--native-tls','--index-url','https://pypi.org/simple')
        Invoke-VoiceSetup $uv ($install + @('--extra-index-url',"https://download.pytorch.org/whl/$target",
            "torch==2.7.1+$target","torchaudio==2.7.1+$target","torchvision==0.22.1+$target","numpy==1.26.4"))
        Invoke-VoiceSetup $uv ($install + @('-r','电脑端\角色依赖.txt'))
        Invoke-VoiceSetup $uv @('pip','check','--python',$python)
        $resources = @('-B','-X','utf8','-m','电脑端.安装角色')
        if ($SourceArchive) { $resources += @('--源码包',$SourceArchive) }
        Invoke-VoiceSetup $python $resources
    }
    Invoke-VoiceSetup $python @('-B','-X','utf8','-m','电脑端.角色朗读')
} finally {
    Pop-Location
}
