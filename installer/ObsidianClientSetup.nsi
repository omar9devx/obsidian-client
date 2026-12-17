; Obsidian Client v2.3 — Windows NSIS System Installer
!include "MUI2.nsh"

!define APP_NAME "Obsidian Client"
!define APP_VERSION "2.3.0"
!define APP_PUBLISHER "Obsidian Client"
!define APP_EXE "ObsidianClient.exe"
!define UNINSTALL_KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\ObsidianClient"

Name "${APP_NAME} ${APP_VERSION}"
OutFile "..\dist\ObsidianClient-Setup-${APP_VERSION}.exe"
InstallDir "$LOCALAPPDATA\Programs\ObsidianClient"
InstallDirRegKey HKCU "Software\ObsidianClient" "InstallDir"
Unicode True
RequestExecutionLevel user
SetCompressor lzma

VIProductVersion "2.3.0.0"
VIAddVersionKey "ProductName" "${APP_NAME}"
VIAddVersionKey "CompanyName" "${APP_PUBLISHER}"
VIAddVersionKey "FileDescription" "Obsidian Client Installer"
VIAddVersionKey "FileVersion" "2.3.0.0"
VIAddVersionKey "ProductVersion" "${APP_VERSION}"
VIAddVersionKey "LegalCopyright" "Copyright (c) 2026 Obsidian Client (MIT License)"
VIAddVersionKey "OriginalFilename" "ObsidianClient-Setup-2.3.0.exe"

!define MUI_ABORTWARNING
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_LICENSE "..\LICENSE"
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!define MUI_FINISHPAGE_RUN "$INSTDIR\${APP_EXE}"
!insertmacro MUI_PAGE_FINISH

!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES

!insertmacro MUI_LANGUAGE "English"
!insertmacro MUI_LANGUAGE "Arabic"

Section "Obsidian Client" SecMain
  SetOutPath "$INSTDIR"
  File "..\dist\${APP_EXE}"
  IfFileExists "..\bin\obsidian-core.exe" 0 +3
    CreateDirectory "$INSTDIR\bin"
    File "/oname=bin\obsidian-core.exe" "..\bin\obsidian-core.exe"
  IfFileExists "..\LICENSE" 0 +2
    File "..\LICENSE"

  WriteRegStr HKCU "Software\ObsidianClient" "InstallDir" "$INSTDIR"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayName" "${APP_NAME} (${APP_VERSION})"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayVersion" "${APP_VERSION}"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "Publisher" "${APP_PUBLISHER}"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayIcon" "$INSTDIR\${APP_EXE},0"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "URLInfoAbout" "https://github.com/omar9devx/obsidian-client"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegDWORD HKCU "${UNINSTALL_KEY}" "NoModify" 1
  WriteRegDWORD HKCU "${UNINSTALL_KEY}" "NoRepair" 1

  CreateDirectory "$SMPROGRAMS\${APP_NAME}"
  CreateShortcut "$SMPROGRAMS\${APP_NAME}\${APP_NAME}.lnk" "$INSTDIR\${APP_EXE}"
  CreateShortcut "$SMPROGRAMS\${APP_NAME}\Uninstall ${APP_NAME}.lnk" "$INSTDIR\Uninstall.exe"
  CreateShortcut "$DESKTOP\${APP_NAME}.lnk" "$INSTDIR\${APP_EXE}"

  WriteUninstaller "$INSTDIR\Uninstall.exe"
SectionEnd

Section "Uninstall"
  Delete "$DESKTOP\${APP_NAME}.lnk"
  RMDir /r "$SMPROGRAMS\${APP_NAME}"
  RMDir /r "$INSTDIR"
  DeleteRegKey HKCU "${UNINSTALL_KEY}"
  DeleteRegKey HKCU "Software\ObsidianClient"
SectionEnd
