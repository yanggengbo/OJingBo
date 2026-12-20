# SPDX-License-Identifier: MPL-2.0
# Local-only substitute for the GitHub Releases endpoints. No live requests.
[CmdletBinding()]
param([Parameter(Mandatory)][string]$Bundle,[Parameter(Mandatory)][string]$Destination)
$ErrorActionPreference='Stop'
$fixtureBundle=(Resolve-Path -LiteralPath $Bundle).ProviderPath
$fixtureCopy=Join-Path ([IO.Path]::GetTempPath()) ("OJingBo-release-"+[guid]::NewGuid().ToString('N'))
[void][IO.Directory]::CreateDirectory($fixtureCopy)
$fixtureMode='normal'
$fixtureInfo=Get-Content -LiteralPath (Join-Path $fixtureBundle 'release.json') -Raw -Encoding UTF8 | ConvertFrom-Json
$fixtureInfo.repository='yanggengbo/-'
$fixtureTag='v'+$fixtureInfo.version
$fixtureInfo|ConvertTo-Json|Set-Content -LiteralPath (Join-Path $fixtureCopy 'release.json') -Encoding UTF8
$fixtureHash=(Get-FileHash -LiteralPath (Join-Path $fixtureCopy 'release.json')).Hash
$fixtureSums=Get-Content -LiteralPath (Join-Path $fixtureBundle 'SHA256SUMS.txt')
$fixtureSums -replace '^.*  release\.json$',"$fixtureHash  release.json" | Set-Content -LiteralPath (Join-Path $fixtureCopy 'SHA256SUMS.txt') -Encoding ASCII
function Invoke-RestMethod($Uri,$Headers,$TimeoutSec) {
    if ($Uri -notin @('https://api.github.com/repos/yanggengbo/-/releases/latest',"https://api.github.com/repos/yanggengbo/-/releases/tags/$fixtureTag")){throw 'Unexpected release request'}
    $names=@('release.json','SHA256SUMS.txt')
    if ($fixtureMode -ne 'missing') {$names+='OJingBo-Portable.zip'}
    $assets=foreach($n in $names) {
        [pscustomobject]@{name=$n; browser_download_url="https://github.com/yanggengbo/-/releases/download/$fixtureTag/$n"}
    }
    return [pscustomobject]@{draft=$false;prerelease=($fixtureMode -eq 'preview');tag_name=$fixtureTag;assets=$assets}
}
function Invoke-WebRequest([uri]$Uri,[switch]$UseBasicParsing,$OutFile,$TimeoutSec) {
    $leaf=$Uri.Segments[-1]
    if($leaf -eq 'OJingBo-Portable.zip') {
        if ($fixtureMode -eq 'corrupt'){[IO.File]::WriteAllText($OutFile,'bad data');return}
        Copy-Item -LiteralPath (Join-Path $fixtureBundle $leaf) -Destination $OutFile
    } else {
        Copy-Item -LiteralPath (Join-Path $fixtureCopy $leaf) -Destination $OutFile
    }
}
$installer=Join-Path $PSScriptRoot '..\Install.ps1'
if(Test-Path -LiteralPath $Destination){throw 'Test destination must not exist.'}
$expectations=@{preview='正式版本';missing='缺少唯一附件';corrupt='文件损坏'}
foreach($test in $expectations.Keys){
    $fixtureMode=$test
    $failed=$false
    try { & $installer -Repository 'yanggengbo/-' -Mode Portable -Destination $Destination }
    catch {
        if (-not $_.Exception.Message.Contains($expectations[$test])){throw}
        $failed=$true
    }
    if(-not $failed -or (Test-Path -LiteralPath $Destination)){throw "Unexpected result in $test"}
    Write-Output "PASS  $test"
}
$fixtureMode='normal'
& $installer -Mode Portable -Destination $Destination
& $installer -Repository 'yanggengbo/-' -Tag $fixtureTag -Mode Portable -Destination $Destination
