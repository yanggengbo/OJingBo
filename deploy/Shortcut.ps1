# SPDX-License-Identifier: MPL-2.0
[CmdletBinding()]
param([string]$AppFolder = $PSScriptRoot)
$ErrorActionPreference = 'Stop'
$dir = (Resolve-Path -LiteralPath $AppFolder).ProviderPath
$file = Join-Path $dir 'OJingBo.exe'
if (-not (Test-Path -LiteralPath $file -PathType Leaf)) {throw '请从便携版目录运行此脚本。'}
$desktop = [Environment]::GetFolderPath('DesktopDirectory')
$path = Join-Path $desktop '哦~鲸播（便携版）.lnk'
$shell = New-Object -ComObject WScript.Shell
$link = $shell.CreateShortcut($path)
if ((Test-Path -LiteralPath $path) -and $link.TargetPath -ne $file) {
    if ((Test-Path -LiteralPath $link.TargetPath) -or $link.Description -ne 'O~JingBo Portable') {
        throw '同名快捷方式属于另一个位置，已保留。'
    }
}
$link.TargetPath = $file
$link.Arguments = ''
$link.WorkingDirectory = $dir
$link.IconLocation = "$file,0"
$link.Description = 'O~JingBo Portable'
$link.Save()
if ($shell.CreateShortcut($path).TargetPath -ne $file) {throw '快捷方式校验失败。'}
Write-Output $path
