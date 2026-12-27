[Setup]
AppName=SAFE PME Express 2.0 (Tunisie)
AppVersion=2.0
DefaultDirName={autopf}\SAFE_ERP\PME_EXPRESS
DefaultGroupName=SAFE ERP Tunisie
OutputBaseFilename=Setup_SAFE_PME_EXPRESS_v2.0
Compression=lzma
SolidCompression=yes

[Files]
Source: "..\standalone_pme_server.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\pme_index.html"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\pme_data.db"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\Lancer_SAFE_PME_Express.cmd"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\SAFE PME Express"; Filename: "{app}\Lancer_SAFE_PME_Express.cmd"
Name: "{commondesktop}\SAFE PME Express"; Filename: "{app}\Lancer_SAFE_PME_Express.cmd"

[Run]
Filename: "{app}\Lancer_SAFE_PME_Express.cmd"; Description: "Lancer SAFE PME Express"; Flags: nowait postinstall skipifsilent
