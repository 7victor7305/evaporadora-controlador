; Instalador de la Evaporadora (Inno Setup 6).
; Se genera con empaquetado\generar_exe.ps1 después del .exe (ver LEEME.md).
; La versión la pasa el script:  ISCC /DVersion=1.0.0 instalador.iss

#ifndef Version
  #define Version "0.0.0"
#endif

[Setup]
AppId={{820A1B71-55F0-4D39-9068-2FCFB1DF75D4}
AppName=Evaporadora
AppVersion={#Version}
AppVerName=Evaporadora {#Version}
AppPublisher=Grupo de Nanofísica - Universidad de Alicante
AppPublisherURL=https://github.com/7victor7305/evaporadora-controlador
AppSupportURL=https://github.com/7victor7305/evaporadora-controlador/issues
DefaultDirName={autopf}\Evaporadora
DefaultGroupName=Evaporadora
UninstallDisplayIcon={app}\Evaporadora.exe
; Se instala para el usuario actual sin pedir permisos de administrador
; (útil en los PCs del laboratorio); se puede elegir «para todos» si se tienen.
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=..\dist
OutputBaseFilename=Evaporadora-{#Version}-instalador
SetupIconFile=..\app\recursos\icono.ico
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"

[Tasks]
Name: "escritorio"; Description: "Crear un acceso directo en el escritorio"; GroupDescription: "Accesos directos:"

[Files]
; (incluye la subcarpeta firmware con el .hex del Arduino)
Source: "..\dist\Evaporadora\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion
; Marca para que el programa guarde los datos en Documentos\Evaporadora
Source: "instalado.txt"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\Evaporadora"; Filename: "{app}\Evaporadora.exe"
Name: "{group}\Carpeta de datos"; Filename: "{userdocs}\Evaporadora"
Name: "{group}\Desinstalar Evaporadora"; Filename: "{uninstallexe}"
Name: "{autodesktop}\Evaporadora"; Filename: "{app}\Evaporadora.exe"; Tasks: escritorio

[Dirs]
Name: "{userdocs}\Evaporadora"; Flags: uninsneveruninstall

[Run]
Filename: "{app}\Evaporadora.exe"; Description: "Abrir Evaporadora ahora"; Flags: nowait postinstall skipifsilent

; Al desinstalar NO se borran los datos de Documentos\Evaporadora.
