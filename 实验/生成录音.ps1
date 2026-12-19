$ErrorActionPreference='Stop'
$root=Split-Path $PSScriptRoot -Parent
$dir=Join-Path $root '实验\标准录音'
$null=[IO.Directory]::CreateDirectory($dir)
$voice=New-Object -ComObject SAPI.SpVoice
$choices=$voice.GetVoices('Language=804','')
if($choices.Count -eq 0){throw '缺少本机中文音色'}
$voice.Voice=$choices.Item(0)
function Write-LocalUtterance([string]$name,[string]$question,[int]$rate) {
    $stream=New-Object -ComObject SAPI.SpFileStream
    $stream.Format.Type=18
    $stream.Open((Join-Path $dir "$name.wav"),3,$false)
    try{
        $voice.Rate=$rate
        $voice.AudioOutputStream=$stream
        [void]$voice.Speak($question)
    }finally{$stream.Close()}
}
Write-LocalUtterance 'short' '数字几' 4
Write-LocalUtterance 'long' '请问这是什么数字' 1
$rows=Import-Csv -LiteralPath (Join-Path $root '视觉测试\题库.csv') -Encoding UTF8
$byQuestion=@{}
foreach ($r in $rows) {
    if(!$byQuestion.ContainsKey($r.问题)){
        Write-LocalUtterance $r.编号 $r.问题 2
        $byQuestion[$r.问题]=$r.编号
    }else{
        Copy-Item -LiteralPath (Join-Path $dir ($byQuestion[$r.问题]+'.wav')) -Destination (Join-Path $dir ($r.编号+'.wav')) -Force
    }
}
Write-Output $voice.Voice.GetDescription()
