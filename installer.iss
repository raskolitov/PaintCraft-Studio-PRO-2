[Setup]
AppName=PaintCraft Studio PRO 2
AppVersion=2.0.0
DefaultDirName={autopf}\PaintCraft Studio PRO 2
DefaultGroupName=PaintCraft Studio PRO 2
OutputDir=installer
OutputBaseFilename=PaintCraftStudioPRO2_Setup
Compression=lzma
SolidCompression=yes

[Files]
Source: "dist\PaintCraftStudioPRO2\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{group}\PaintCraft Studio PRO 2"; Filename: "{app}\PaintCraftStudioPRO2.exe"
Name: "{commondesktop}\PaintCraft Studio PRO 2"; Filename: "{app}\PaintCraftStudioPRO2.exe"
