# SPDX-License-Identifier: MPL-2.0
# Exercises the registration helper using dummy files, a temporary registry
# subkey and redirected desktop folders. Never targets an installed program.
[CmdletBinding()]
param()
$ErrorActionPreference='Stop'
$id=[guid]::NewGuid().ToString('N')
$root=Join-Path ([IO.Path]::GetTempPath()) "OJingBo-qa-$id"
$data=Join-Path $root 'Programs\OJingBo\app-2.1.0-1'
$desktop=Join-Path $root '重定向 桌面'
$start=Join-Path $root 'StartMenu'
$reg="Software\OJingBo-QA-$id"
foreach($d in @($data,$desktop,$start)){[void][IO.Directory]::CreateDirectory($d)}
$cs=Get-Content -LiteralPath (Join-Path $PSScriptRoot '..\deploy\SetupBridge.cs') -Encoding UTF8 -Raw
$cs=$cs.Replace('Software\Microsoft\Windows\CurrentVersion\Uninstall\OJingBo',$reg)
$cs=$cs.Replace('Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory)',('@"' + $desktop + '"'))
$cs=$cs.Replace('Environment.GetFolderPath(Environment.SpecialFolder.Programs)',('@"' + $start + '"'))
$cs=$cs.Replace('Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData)',('@"' + $root + '"'))
if($cs -match 'Environment.GetFolderPath|CurrentVersion\\Uninstall' -or -not $cs.Contains($reg)){throw 'Test isolation failed.'}
$code=Join-Path $root 'MockBridge.cs'
$mock=Join-Path $root 'MockBridge.exe'
[IO.File]::WriteAllText($code,$cs,[Text.UTF8Encoding]::new($true))
& "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo "/out:$mock" /r:Microsoft.CSharp.dll $code
if($LASTEXITCODE){throw 'Compile failed'}
$fake=Join-Path $data 'OJingBo.exe'
$personal=Join-Path $data 'my-video.txt'
$link=Join-Path $desktop '哦~鲸播.lnk'
$startLink=Join-Path $start '哦~鲸播.lnk'
[IO.File]::WriteAllText($fake,'dummy')
[IO.File]::WriteAllText((Join-Path $data 'Uninstall.exe'),'dummy')
[IO.File]::WriteAllText($personal,'keep this untracked file')
[IO.File]::WriteAllText((Join-Path $data 'distribution.sha256'),(Get-FileHash -LiteralPath $fake).Hash.ToLowerInvariant()+'  OJingBo.exe')
& $mock check $data
if($LASTEXITCODE){throw 'Manifest verification failed'}
& $mock register $data '2.1.0'
if($LASTEXITCODE -or -not (Test-Path -LiteralPath $link) -or -not (Test-Path -LiteralPath $startLink)){throw 'Redirected links missing'}
if((Get-ItemProperty -LiteralPath "HKCU:\$reg").InstallLocation -ne $data){throw 'Mock registration failed'}
& $mock uninstall $data
if($LASTEXITCODE -or (Test-Path -LiteralPath "HKCU:\$reg") -or (Test-Path -LiteralPath $fake) -or
   (Test-Path -LiteralPath $link) -or (Test-Path -LiteralPath $startLink) -or
   (Get-Content -LiteralPath $personal -Raw) -ne 'keep this untracked file'){throw 'Sandbox cleanup failed'}
Write-Output 'PASS  Isolated uninstall, untracked file, redirected desktop and Start Menu'
$parent=[IO.Path]::GetFullPath([IO.Path]::GetTempPath()).TrimEnd('\')
if((Split-Path -Parent $root) -eq $parent -and (Split-Path -Leaf $root) -eq "OJingBo-qa-$id" -and
    -not ((Get-Item -LiteralPath $root).Attributes -band [IO.FileAttributes]::ReparsePoint)){
    Remove-Item -LiteralPath $root -Recurse -Force
}
