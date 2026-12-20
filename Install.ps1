# SPDX-License-Identifier: MPL-2.0
# Windows PowerShell 5.1 / PowerShell 7. This file must be saved as UTF-8 with BOM.
[CmdletBinding(DefaultParameterSetName='Web')]
param(
    [Parameter(ParameterSetName='Web')][string]$Repository,
    [Parameter(ParameterSetName='Web')][ValidatePattern('^v[0-9]+\.[0-9]+\.[0-9]+$')][string]$Tag,
    [Parameter(Mandatory,ParameterSetName='Local')][string]$ReleaseDir,
    [ValidateSet('Standard','Portable','Source')][string]$Mode='Standard',
    [string]$Destination,
    [string]$VsrPath,
    [switch]$Shortcut,
    [switch]$Launch
)
$ErrorActionPreference='Stop'
$ProgressPreference='SilentlyContinue'
Set-StrictMode -Version Latest
if ($env:OS -ne 'Windows_NT' -or -not [Environment]::Is64BitOperatingSystem -or
    $env:PROCESSOR_ARCHITECTURE -eq 'ARM64') {throw '需要 Windows x64。'}
if ($Mode -eq 'Standard' -and $Destination) {throw '标准版使用当前用户目录。'}
if ($Shortcut -and $Mode -eq 'Source') {throw '源码部署请使用项目内的虚拟环境启动。'}
$localInstall = $PSCmdlet.ParameterSetName -eq 'Local'
$headers = @{ 'User-Agent'='OJingBo-Installer'; 'Accept'='application/vnd.github+json' }
$tmp = Join-Path ([IO.Path]::GetTempPath()) ('OJingBo-setup-'+[guid]::NewGuid().ToString('N'))
$previousVsr=$env:OJINGBO_VSR_SOURCE
$previousReport=$env:OJINGBO_REPORT_COPY
$report = Join-Path $tmp 'result.json'
$stage=$null
$created=$false
$stable=$null
$pythonExe=$null
$entry=$null
function Get-ReleaseFile([string]$Name) {
    if ($localInstall) {
        $path=Join-Path $ReleaseDir $Name
        if(-not (Test-Path -LiteralPath $path -PathType Leaf)){throw "发布目录缺少 $Name"}
        return (Resolve-Path -LiteralPath $path).ProviderPath
    }
    $found=@($stable.assets | Where-Object { $_.name -ceq $Name })
    if($found.Count -ne 1){throw "正式版缺少唯一附件 $Name"}
    $url=[uri]$found[0].browser_download_url
    $expected="https://github.com/$Repository/releases/download/$Tag/$Name"
    if($url.AbsoluteUri -ne $expected){throw "发布来源不匹配 $Name"}
    $path=Join-Path $tmp $Name
    Invoke-WebRequest -Uri $url -UseBasicParsing -OutFile $path -TimeoutSec 1800
    if(($found[0].PSObject.Properties.Name -contains 'digest') -and $found[0].digest) {
        if("sha256:$((Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash)" -ne $found[0].digest) {
            throw "GitHub 附件摘要不匹配 $Name"
        }
    }
    return $path
}
function Get-CheckedFile([string]$Name) {
    $value=@($sums | Where-Object { $_ -cmatch ('^[a-fA-F0-9]{64}  '+[regex]::Escape($Name)+'$') })
    if ($value.Count -ne 1){throw "缺少唯一 SHA-256 记录 $Name"}
    $path=Get-ReleaseFile $Name
    if ((Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash -ne $value[0].Substring(0,64)) {
        throw "文件损坏或来源不符，已停止安装 $Name"
    }
    return $path
}
function Expand-CheckedFile([string]$Path,[string]$Folder,[switch]$ResourcesOnly) {
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $zip=[IO.Compression.ZipFile]::OpenRead($Path)
    try {
        foreach($item in $zip.Entries) {
            $rel=$item.FullName
            if (-not $rel.StartsWith('OJingBo/') -or $rel.Contains('..') -or $rel -match '[:\\]' ) {
                throw "压缩包路径异常 $rel"
            }
            $rel=$rel.Substring('OJingBo/'.Length)
            if (-not $rel -or $rel.EndsWith('/')) {continue}
            if ($ResourcesOnly) {
                if ($rel -notin @('_internal/resources/bin/ffmpeg.exe','_internal/resources/bin/ffprobe.exe','_internal/resources/depth/small.onnx')) {continue}
                $rel=$rel.Substring('_internal/'.Length)
            }
            $dest=[IO.Path]::GetFullPath((Join-Path $Folder $rel))
            if (-not $dest.StartsWith($Folder+'\',[StringComparison]::OrdinalIgnoreCase)) {throw '解压路径越界。'}
            [void][IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($dest))
            [IO.Compression.ZipFileExtensions]::ExtractToFile($item,$dest,$false)
        }
    } finally {$zip.Dispose()}
}
function Get-ProjectPython {
    $launcher=Get-Command py.exe -ErrorAction SilentlyContinue
    if ($launcher) {
        try {
            $check=& $launcher.Source -3.12 -c "import sys;print(sys.executable if sys.maxsize>2**32 else '')" 2>$null
            if ($LASTEXITCODE -eq 0 -and $check){return $check}
        } catch { Write-Verbose 'Python 3.12 is not registered with the launcher.' }
    }
    $path=Join-Path $env:LOCALAPPDATA 'Programs\Python\Python312\python.exe'
    if(-not (Test-Path -LiteralPath $path)) {
        if(-not (Get-Command winget.exe -ErrorAction SilentlyContinue)) {throw '请先安装 Python 3.12 x64，或改用标准版。'}
        & winget.exe install --exact --id Python.Python.3.12 --source winget --scope user --architecture x64 | Out-Host
        if($LASTEXITCODE -ne 0){ throw 'Python 3.12 安装中止。' }
    }
    if(-not (Test-Path -LiteralPath $path)){throw '找不到用户版 Python 3.12 x64。'}
    return $path
}
function Invoke-Probe([string]$File,[string]$Main='') {
    $arguments="--quick-test ""$report"""
    if ($Main){$arguments=" -B ""$Main"" $arguments"}
    $process=Start-Process -FilePath $File -ArgumentList $arguments -WindowStyle Hidden -Wait -PassThru
    if($process.ExitCode -ne 0){throw "应用自检失败，代码 $($process.ExitCode)"}
}
function Read-Probe {
    $status=Get-Content -LiteralPath $report -Raw -Encoding UTF8 | ConvertFrom-Json
    if(-not $status.ok -or $status.version -ne $version -or $status.mode -ne 'quick' -or @($status.engines).Count -lt 2){
        throw '自检报告无效或版本不符。'
    }
    return $status
}
function Test-Distribution([string]$Folder) {
    $list=Join-Path $Folder 'distribution.sha256'
    if(-not (Test-Path -LiteralPath $list)){return $false}
    foreach($line in (Get-Content -LiteralPath $list -Encoding UTF8)){
        if($line -notmatch '^([a-f0-9]{64})  (.+)$'){return $false}
        $n=$Matches[2]; $hash=$Matches[1]
        if($n.Contains('..') -or $n -match '[:\\]' -or $n.StartsWith('/')){return $false}
        $p=Join-Path $Folder $n
        if(-not (Test-Path -LiteralPath $p -PathType Leaf) -or (Get-FileHash -LiteralPath $p -Algorithm SHA256).Hash -ne $hash){return $false}
    }
    return $true
}
try {
    [void][IO.Directory]::CreateDirectory($tmp)
    if($VsrPath){$env:OJINGBO_VSR_SOURCE=(Resolve-Path -LiteralPath $VsrPath).ProviderPath}
    if (-not $localInstall) {
        if (-not $Repository) {
            $info=Join-Path $PSScriptRoot 'resources\release.json'
            if(Test-Path -LiteralPath $info){$Repository=(Get-Content -LiteralPath $info -Raw -Encoding UTF8|ConvertFrom-Json).repository}
        }
        if(-not $Repository){$Repository='yanggengbo/-'}
        if($Repository -notmatch '\A(?:yanggengbo/-|[a-z0-9][a-z0-9-]{0,38}/OJingBo)\z'){throw '请核实仓库地址。官方仓库为 yanggengbo/-。'}
        [Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12
        $suffix=if($Tag){"tags/$Tag"}else{'latest'}
        $stable=Invoke-RestMethod -Uri "https://api.github.com/repos/$Repository/releases/$suffix" -Headers $headers -TimeoutSec 35
        if($stable.draft -or $stable.prerelease -or $stable.tag_name -notmatch '^v[0-9]+\.[0-9]+\.[0-9]+$'){throw '未找到可用的正式版本。'}
        $Tag=$stable.tag_name
    }
    $sums=Get-Content -LiteralPath (Get-ReleaseFile 'SHA256SUMS.txt') -Encoding UTF8
    $meta=Get-Content -LiteralPath (Get-CheckedFile 'release.json') -Raw -Encoding UTF8|ConvertFrom-Json
    $version=[string]$meta.version
    if($version -notmatch '^[0-9]+\.[0-9]+\.[0-9]+$' -or $meta.arch -ne 'win-x64' -or
        (-not $localInstall -and ($Tag -ne "v$version" -or $meta.repository -ne $Repository))){throw '版本、仓库或架构不匹配。'}
    if($Mode -eq 'Standard'){$Destination=$env:LOCALAPPDATA}
    if(-not $Destination){$Destination=Join-Path $env:LOCALAPPDATA "OJingBo\$Mode-$version"}
    $target=[IO.Path]::GetFullPath($Destination).TrimEnd('\')
    $drive=[IO.DriveInfo]::new([IO.Path]::GetPathRoot($target))
    $need=if($Mode -eq 'Source'){6GB}else{3GB}
    if($drive.AvailableFreeSpace -lt $need){throw "请先释放 $([int]($need/1GB)) GB 磁盘空间。"}
    $reuse=$false
    if ($Mode -eq 'Standard') {
        $key='HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\OJingBo'
        if(Test-Path -LiteralPath $key) {
            $record=Get-ItemProperty -LiteralPath $key
            $installed=$record.InstallLocation
            if([version]$record.DisplayVersion -gt [version]$version){throw '检测到更高版本，已保留。'}
            $exe=Join-Path $installed 'OJingBo.exe'
            $links=@('DesktopDirectory','Programs')|ForEach-Object {Join-Path ([Environment]::GetFolderPath($_)) '哦~鲸播.lnk'}
            $shell=New-Object -ComObject WScript.Shell
            $broken=@($links|Where-Object { -not (Test-Path -LiteralPath $_) -or $shell.CreateShortcut($_).TargetPath -ne $exe })
            if ($record.DisplayVersion -eq $version -and $broken.Count -eq 0 -and
                (Test-Path -LiteralPath (Join-Path $installed 'distribution.sha256') -PathType Leaf) -and
                (Test-Path -LiteralPath $exe) -and (Get-FileHash -LiteralPath $exe).Hash -eq $meta.exeSha256 -and
                (Get-FileHash -LiteralPath (Join-Path $installed 'distribution.sha256')).Hash -eq $meta.inventorySha256 -and
                (Test-Distribution $installed)) {
                $reuse=$true
                Invoke-Probe $exe
            }
        }
        if (-not $reuse) {
            $setup=Get-CheckedFile 'OJingBo-Setup.exe'
            $env:OJINGBO_REPORT_COPY=$report
            $proc=Start-Process -FilePath $setup -ArgumentList '/S' -WindowStyle Hidden -PassThru -Wait
            if($proc.ExitCode -ne 0){throw "安装程序返回 $($proc.ExitCode)，请检查驱动、磁盘和快捷方式冲突。"}
            $installed=(Get-ItemProperty -LiteralPath $key).InstallLocation
        }
        $entry=Join-Path $installed 'OJingBo.exe'
        $status=Read-Probe
        $desktop=Join-Path ([Environment]::GetFolderPath('DesktopDirectory')) '哦~鲸播.lnk'
        $shell=New-Object -ComObject WScript.Shell
        if(-not (Test-Path -LiteralPath $desktop) -or $shell.CreateShortcut($desktop).TargetPath -ne $entry){throw '请检查桌面快捷方式。'}
    } else {
        if (Test-Path -LiteralPath $target) {
            if($Mode -eq 'Source'){throw '目标源码目录已存在，保留已有修改。请指定新目录或直接运行现有环境。'}
            if((Get-FileHash -LiteralPath (Join-Path $target 'distribution.sha256')).Hash -ne $meta.inventorySha256 -or
                -not (Test-Distribution $target)){throw '目标位置含其他版本或不完整，请选择空闲路径。'}
            $reuse=$true
        }
        if(-not $reuse){
            $archive=Get-CheckedFile 'OJingBo-Portable.zip'
            if($Mode -eq 'Source'){$source=Get-CheckedFile 'OJingBo-Source.zip'}
            $stage=$target+'.install-'+[guid]::NewGuid().ToString('N')
            [void][IO.Directory]::CreateDirectory($stage)
            if($Mode -eq 'Portable'){
                Expand-CheckedFile $archive $stage
                Invoke-Probe (Join-Path $stage 'OJingBo.exe')
                $status=Read-Probe
            } else {
                Expand-CheckedFile $source $stage
                Expand-CheckedFile $archive $stage -ResourcesOnly
            }
            [IO.Directory]::Move($stage,$target)
            $created=$true
        }
        if($Mode -eq 'Source') {
            $entry=Join-Path $target 'main.py'
            $pythonExe=Join-Path $target '.venv\Scripts\python.exe'
            $pythonHome=Get-ProjectPython
            & $pythonHome -m venv (Join-Path $target '.venv')
            if($LASTEXITCODE){throw '创建隔离环境失败。'}
            & $pythonExe -m pip install --disable-pip-version-check --only-binary=:all: -r (Join-Path $target 'requirements.txt') | Out-Host
            if($LASTEXITCODE){throw '依赖安装失败。'}
            Invoke-Probe $pythonExe $entry
            $status=Read-Probe
        } else {
            $entry=Join-Path $target 'OJingBo.exe'
            if($reuse){Invoke-Probe $entry; $status=Read-Probe}
            if($Shortcut){& (Join-Path $target 'Shortcut.ps1') | Out-Host}
        }
    }
    if(-not (Test-Path -LiteralPath $entry -PathType Leaf)){throw '启动文件缺失。'}
    if($Launch) {
        if($pythonExe){Start-Process -FilePath (Join-Path $target '.venv\Scripts\pythonw.exe') -ArgumentList """$entry""" -WorkingDirectory $target -WindowStyle Normal}
        else{Start-Process -FilePath $entry -WorkingDirectory (Split-Path -Parent $entry) -WindowStyle Normal}
    }
    [pscustomobject]@{ok=$true;version=$version;mode=$Mode;reused=$reuse;entry=$entry;python=$pythonExe;gpu=$status.gpu;engine=$status.engines[0].actual;fallback=$status.engines[0].fallback;encoder=$status.encoder;checks=$status.checks} | ConvertTo-Json -Depth 4
} catch {
    if(Test-Path -LiteralPath $report){Write-Warning (Get-Content -LiteralPath $report -Raw -Encoding UTF8)}
    if($created){Write-Warning "已保留本次新建的文件 $target"}
    if($stage -and (Test-Path -LiteralPath $stage)){Write-Warning "未完成的解压目录 $stage"}
    throw
} finally {
    $env:OJINGBO_VSR_SOURCE=$previousVsr
    $env:OJINGBO_REPORT_COPY=$previousReport
    $tempRoot=[IO.Path]::GetFullPath([IO.Path]::GetTempPath()).TrimEnd('\')
    if((Test-Path -LiteralPath $tmp) -and (Split-Path -Parent $tmp) -eq $tempRoot -and
        (Split-Path -Leaf $tmp) -match '^OJingBo-setup-[a-f0-9]{32}$' -and
        -not ((Get-Item -LiteralPath $tmp).Attributes -band [IO.FileAttributes]::ReparsePoint)){
        Remove-Item -LiteralPath $tmp -Force -Recurse
    }
}
