; SPDX-License-Identifier: MPL-2.0
Unicode true
RequestExecutionLevel user
!include "MUI2.nsh"
!include "x64.nsh"
!include "LogicLib.nsh"
!define PRODUCT "哦~鲸播"
Name "${PRODUCT}  ${VERSION}"
OutFile "${OUTPUT}\OJingBo-Setup.exe"
BrandingText "O~JingBo   /   本地 AI 视频修复"
InstallDir "$LOCALAPPDATA\Programs\OJingBo"
SetCompressor zlib
CRCCheck on
ShowInstDetails show
ShowUninstDetails show
VIProductVersion "${VERSION}.0"
VIAddVersionKey /LANG=2052 "ProductName" "哦~鲸播 / O~JingBo"
VIAddVersionKey /LANG=2052 "FileDescription" "哦~鲸播 安装程序"
VIAddVersionKey /LANG=2052 "FileVersion" "${VERSION}"
VIAddVersionKey /LANG=2052 "LegalCopyright" "OJingBo contributors · MPL-2.0"
!define MUI_ICON "..\resources\icon.ico"
!define MUI_UNICON "..\resources\icon.ico"
!define MUI_ABORTWARNING
!define MUI_WELCOMEPAGE_TITLE "欢迎安装哦~鲸播"
!define MUI_WELCOMEPAGE_TEXT "本地 AI 视频修复与画质增强。官方版可免费下载，无需购买激活码。$\r$\n$\r$\n将为当前用户安装软件，创建桌面和开始菜单快捷方式，并用合成视频测试画质增强。测试过程无需使用您的视频。$\r$\n$\r$\n请先关闭正在运行的哦~鲸播。自有代码采用 MPL 2.0，第三方组件各自适用原许可。"
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_INSTFILES
!define MUI_FINISHPAGE_RUN "$R0\OJingBo.exe"
!define MUI_FINISHPAGE_RUN_TEXT "打开哦~鲸播"
!define MUI_FINISHPAGE_TEXT "桌面快捷方式已创建，预览和导出测试通过。$\r$\n$\r$\n打开软件并拖入视频，即可开始本地处理。"
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "SimpChinese"

Function .onInit
  SetShellVarContext current
  ${IfNot} ${RunningX64}
    MessageBox MB_ICONSTOP "请使用 64 位 Windows。" /SD IDOK
    SetErrorLevel 7
    Abort
  ${EndIf}
  System::Call 'kernel32::CreateMutexW(p 0, i 0, w "Local\OJingBo.Setup") p.r5 ?e'
  Pop $6
  ${If} $6 = 183
    SetErrorLevel 8
    Abort
  ${EndIf}
FunctionEnd

Section "安装"
  StrCpy $INSTDIR "$LOCALAPPDATA\Programs\OJingBo"
  System::Call 'kernel32::GetTickCount() i.r1'
  IntFmt $1 "%u" $1
  StrCpy $R0 "$INSTDIR\app-${VERSION}-$1"
  StrCpy $R1 "$LOCALAPPDATA\OJingBo\install-$1.json"
  IfFileExists "$R0\*.*" early
  InitPluginsDir
  File "/oname=$PLUGINSDIR\SetupBridge.exe" "${TOOLS}\SetupBridge.exe"
  CreateDirectory "$LOCALAPPDATA\OJingBo"
  SetOutPath "$R0"
  IfErrors early
  DetailPrint "正在解压本地视频处理组件…"
  File /r "${PAYLOAD}\*.*"
  IfErrors fail
  SetOutPath "$PLUGINSDIR"
  DetailPrint "正在核对程序文件…"
  nsExec::ExecToLog '"$PLUGINSDIR\SetupBridge.exe" check "$R0"'
  Pop $2
  StrCmp $2 0 +2
  Goto fail
  DetailPrint "正在用合成短片测试引擎、预览和导出，请稍候…"
  ClearErrors
  ExecWait '"$R0\OJingBo.exe" --quick-test "$R1"' $2
  IfErrors fail
  StrCmp $2 0 +2
  Goto fail
  IfFileExists "$R1" verified fail
  verified:
  ClearErrors
  WriteUninstaller "$R0\Uninstall.exe"
  IfErrors fail
  nsExec::ExecToLog '"$PLUGINSDIR\SetupBridge.exe" register "$R0" "${VERSION}"'
  Pop $2
  StrCmp $2 0 done
  fail:
    SetOutPath "$PLUGINSDIR"
    DetailPrint "安装未完成，旧版入口保持不变。"
    nsExec::ExecToLog '"$PLUGINSDIR\SetupBridge.exe" discard "$R0"'
    Pop $2
    Delete "$R0\Uninstall.exe"
    RMDir "$R0"
  early:
    MessageBox MB_ICONSTOP "安装未完成，请检查磁盘空间、显卡驱动或同名快捷方式。若已生成测试报告，路径为 $R1" /SD IDOK
    SetErrorLevel 9
    Abort
  done:
    SetErrorLevel 0
SectionEnd

Section "Uninstall"
  SetShellVarContext current
  InitPluginsDir
  File "/oname=$PLUGINSDIR\SetupBridge.exe" "${TOOLS}\SetupBridge.exe"
  SetOutPath "$PLUGINSDIR"
  nsExec::ExecToLog '"$PLUGINSDIR\SetupBridge.exe" uninstall "$INSTDIR"'
  Pop $2
  StrCmp $2 0 ok
  MessageBox MB_ICONSTOP "请先关闭应用，确认安装目录完整后重试。" /SD IDOK
  SetErrorLevel 10
  Abort
  ok:
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
  RMDir "$LOCALAPPDATA\Programs\OJingBo"
  SetErrorLevel 0
SectionEnd
