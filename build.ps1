# SPDX-License-Identifier: MPL-2.0
[CmdletBinding()]
param(
    [string]$Python = (Join-Path $PSScriptRoot '.venv\Scripts\python.exe'),
    [string]$NSIS = '',
    [string]$Output = (Join-Path $PSScriptRoot 'release'),
    [string]$Artifacts = (Join-Path $PSScriptRoot 'build')
)
$ErrorActionPreference='Stop'
$env:PYTHONUTF8='1'
$env:PYTHONDONTWRITEBYTECODE='1'
Push-Location -LiteralPath $PSScriptRoot
try {
    $py=(Resolve-Path -LiteralPath $Python).ProviderPath
    $tools=[IO.Path]::GetFullPath($Artifacts)
    $outputPath=[IO.Path]::GetFullPath($Output)
    $dir=Join-Path $tools 'dist\OJingBo'
    if(Test-Path -LiteralPath $dir){throw '构建目录已有程序，使用新的 -Artifacts 目录。'}
    if((Test-Path -LiteralPath $outputPath) -and (Get-ChildItem -LiteralPath $outputPath -Force)){throw '请使用空的 -Output 目录。'}
    [void][IO.Directory]::CreateDirectory($tools)
    if(-not $NSIS){
        $archive=Join-Path $tools 'nsis-3.13.zip'
        if(-not (Test-Path -LiteralPath $archive)){
            Invoke-WebRequest -UseBasicParsing -Uri 'https://downloads.sourceforge.net/project/nsis/NSIS%203/3.13/nsis-3.13.zip' -OutFile $archive
        }
        if((Get-FileHash -LiteralPath $archive).Hash -ne 'BA63DFFC4410EE89193E1CB5A41989991BD77C61068DA17E3156D136B7B0B3D8'){throw 'NSIS 校验失败。'}
        Expand-Archive -LiteralPath $archive -DestinationPath $tools
        $NSIS=Join-Path $tools 'nsis-3.13\Bin\makensis.exe'
    }
    $version=& $py -c 'from studio.brand import VERSION;print(VERSION)'
    if($LASTEXITCODE -or $version -notmatch '^\d+\.\d+\.\d+$'){throw '版本号错误。'}
    & $py -c "from studio.components import RES,verify; verify(RES, 'core')"
    if($LASTEXITCODE){throw '请先按 README 准备本地运行资源。'}
    & $py tools/build_icon.py
    if($LASTEXITCODE){throw '图标编译失败。'}
    & $py -m unittest discover -s tests -v
    if($LASTEXITCODE){throw '单元测试失败。'}
    & "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /codepage:65001 /optimize+ "/out:$tools\SetupBridge.exe" /r:Microsoft.CSharp.dll deploy\SetupBridge.cs
    if($LASTEXITCODE){throw '安装辅助工具编译失败。'}
    & $py -m PyInstaller --workpath "$tools\tmpbuild" --distpath "$tools\dist" OJingBo.spec
    if($LASTEXITCODE){throw '生成程序失败。'}
    & $py tests/check_icon.py "$dir\OJingBo.exe"
    if($LASTEXITCODE){throw '图标校验失败。'}
    & $py tests/portable.py "$dir\OJingBo.exe"
    if($LASTEXITCODE){throw '基础版自检失败。'}
    & $py tools/payload.py $dir $outputPath
    if($LASTEXITCODE){throw '生成便携版失败。'}
    & $NSIS /V3 "/DVERSION=$version" "/DOUTPUT=$outputPath" "/DTOOLS=$tools" "/DPAYLOAD=$dir" deploy\installer.nsi
    if($LASTEXITCODE){throw '生成安装程序失败。'}
    & $py tools/release.py $dir $outputPath
    if($LASTEXITCODE){throw '生成源代码和校验清单失败。'}
    Get-ChildItem -LiteralPath $outputPath -File
} finally {Pop-Location}
