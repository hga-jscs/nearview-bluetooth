param([switch]$Local,[switch]$Speech,[switch]$EnhancedSpeech,[switch]$Full)
if($Full){$Local=$true;$EnhancedSpeech=$true}
if($EnhancedSpeech){$Speech=$true}
$ErrorActionPreference='Stop'
$env:PYTHONUTF8='1'
$env:PYTHONDONTWRITEBYTECODE='1'
Set-Location -LiteralPath $PSScriptRoot
$envDir=Join-Path $PSScriptRoot '.venv'
$python=Join-Path $envDir 'Scripts\python.exe'
$useUv=Get-Command -Name uv.exe -CommandType Application -ErrorAction SilentlyContinue
function Invoke-Checked {
    param([string]$Executable,[string[]]$Arguments)
    & $Executable @Arguments
    if($LASTEXITCODE -ne 0){throw "运行失败，请检查 $Executable 的提示。"}
}
if(!(Test-Path -LiteralPath $python)){
    if(Test-Path -LiteralPath $envDir){throw '.venv 已存在但缺少解释器，请检查后重试。'}
    if($useUv){Invoke-Checked $useUv.Source @('venv','--python','3.11',$envDir)}
    elseif(Get-Command -Name py.exe -ErrorAction SilentlyContinue){
        Invoke-Checked 'py.exe' @('-3.11','-m','venv',$envDir)
    }elseif(Get-Command -Name python.exe -ErrorAction SilentlyContinue){
        Invoke-Checked 'python.exe' @('-c','import sys; assert sys.version_info[:2]==(3,11)')
        Invoke-Checked 'python.exe' @('-m','venv',$envDir)
    }else{throw '请先安装 Python 3.11 x64（含 Tk）或 uv。'}
}
Invoke-Checked $python @('-c','import sys; assert sys.version_info[:2]==(3,11) and sys.maxsize>2**32')
$requirements=if($Local){'本地推理依赖.txt'}else{'requirements.txt'}
$packages=@('-r',$requirements,'-c','开发说明\依赖版本.txt')
if($Speech -and !$Local){$packages+='vosk==0.3.45'}
if($EnhancedSpeech){$packages+='sherpa-onnx==2.0.4'}
if($useUv){
    Invoke-Checked $useUv.Source (@('pip','install','--quiet','--python',$python)+$packages)
}else{
    Invoke-Checked $python (@('-m','pip','install','--disable-pip-version-check')+$packages)
}
Invoke-Checked $python @('-B','-c','from 电脑端.工作台 import Desk; from 电脑端.视觉结果 import Review; from 电脑端.视觉接口 import ApiConfig')
if ($Local -or $Speech) {
    Invoke-Checked $python @('-B','-m','电脑端.安装语音')
}
if($EnhancedSpeech){Invoke-Checked $python @('-B','-m','电脑端.安装精听')}
if($Full){
    Invoke-Checked $python @('-B','-m','电脑端.安装朗读')
    Invoke-Checked $python @('-B','-m','电脑端.安装视觉')
}
Write-Host "开发环境就绪。使用 $python 启动。"
