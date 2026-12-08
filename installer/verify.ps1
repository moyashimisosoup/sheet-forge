param([Parameter(Mandatory=$true)][string]$SetupA,[Parameter(Mandatory=$true)][string]$SetupB)
$ErrorActionPreference='Stop'
$SetupA=(Resolve-Path $SetupA).Path
$SetupB=(Resolve-Path $SetupB).Path
function Get-SetupVersion($file){
  $name=[IO.Path]::GetFileName($file)
  if($name -notmatch '^SheetForge-Setup-([0-9]{1,2}\.[0-9]{1,2}\.[0-9]{1,2})\.exe
$key='HKCU:\Software\Sheet Forge\Installer'
$data=Join-Path $env:LOCALAPPDATA 'Sheet Forge'
$target=Join-Path $env:LOCALAPPDATA 'Programs\Sheet Forge CI 日本語'
$unknown=Join-Path $env:LOCALAPPDATA 'Programs\Sheet Forge CI Occupied'
$desktopLink=Join-Path ([Environment]::GetFolderPath('DesktopDirectory')) 'Sheet Forge.lnk'
$menuLink=Join-Path ([Environment]::GetFolderPath('Programs')) 'Sheet Forge\Sheet Forge.lnk'
$startupLink=Join-Path ([Environment]::GetFolderPath('Startup')) 'Sheet Forge.lnk'
foreach($item in @($key,$data,$target,$unknown,$desktopLink,$menuLink,$startupLink)){
  if(Test-Path $item){throw 'Existing fixture; refusing to modify'}
}
function Invoke-Setup($setup,$dir,$tasks,$name,[bool]$ok){
  $log=Join-Path $PWD "$name.log"
  $args=@('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART','/LANG=japanese',('/DIR="'+$dir+'"'),('/TASKS="'+$tasks+'"'),('/LOG="'+$log+'"'))
  $p=Start-Process -FilePath $setup -ArgumentList $args -PassThru
  if(!$p.WaitForExit(120000)){$p.Kill();throw 'Setup timeout'}
  if(($p.ExitCode -eq 0) -ne $ok){if(Test-Path $log){Get-Content $log -Tail 40};throw "Unexpected setup exit $($p.ExitCode)"}
}
function Smoke($exe){
  if(!(Test-Path $exe)){throw 'Missing installed exe'}
  $p=Start-Process -FilePath $exe -ArgumentList '--self-test' -PassThru
  if(!$p.WaitForExit(60000)){$p.Kill();throw 'Smoke timeout'}
  if($p.ExitCode -ne 0){throw 'Smoke failed'}
}
Add-Type -TypeDefinition @'
using System;
using System.Text;
using System.Runtime.InteropServices;
using System.Runtime.InteropServices.ComTypes;
[ComImport, Guid("000214F9-0000-0000-C000-000000000046"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
public interface IForgeShellLinkW {
  [PreserveSig] int GetPath([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder path,int length,IntPtr findData,uint flags);
  void GetIDList(); void SetIDList(); void GetDescription(); void SetDescription();
  void GetWorkingDirectory(); void SetWorkingDirectory();
  [PreserveSig] int GetArguments([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder args,int length);
}
public static class ForgePaths {
  [DllImport("kernel32.dll", CharSet=CharSet.Unicode, SetLastError=true)]
  private static extern uint GetLongPathName(string shortPath, StringBuilder longPath, uint length);
  public static string[] ReadLink(string path) {
    object obj=Activator.CreateInstance(Type.GetTypeFromCLSID(new Guid("00021401-0000-0000-C000-000000000046")));
    try {
      ((IPersistFile)obj).Load(path,0);
      var link=(IForgeShellLinkW)obj;
      var target=new StringBuilder(32768);
      var args=new StringBuilder(32768);
      Marshal.ThrowExceptionForHR(link.GetPath(target,target.Capacity,IntPtr.Zero,4));
      Marshal.ThrowExceptionForHR(link.GetArguments(args,args.Capacity));
      return new[]{target.ToString(),args.ToString()};
    } finally { Marshal.FinalReleaseComObject(obj); }
  }
  public static string LongPath(string path) {
    var b=new StringBuilder(32768);
    uint n=GetLongPathName(path,b,(uint)b.Capacity);
    if(n==0 || n>=b.Capacity) return System.IO.Path.GetFullPath(path);
    return b.ToString();
  }
}
'@
function Assert-Link($path,$exe){
  if(!(Test-Path $path)){throw 'Missing shortcut'}
  $link=[ForgePaths]::ReadLink($path)
  $actual=[ForgePaths]::LongPath($link[0])
  $expected=[ForgePaths]::LongPath($exe)
  if($actual -ne $expected -or $link[1] -ne ''){throw "Incorrect shortcut: $path actual=[$actual] expected=[$expected] arguments=[$($link[1])]"}
}
New-Item -ItemType Directory -Path (Join-Path $data 'Data'),(Join-Path $data 'Updates'),$unknown -Force | Out-Null
$canary=Join-Path $data 'Data\fictional-preserve.txt'
$inbox=Join-Path $data 'Updates\fixture.txt'
$outside=Join-Path $unknown 'untouched.txt'
Set-Content $canary 'SYNTHETIC-DATA'
Set-Content $inbox 'SYNTHETIC-INBOX'
Set-Content $outside 'SYNTHETIC-UNRELATED'
if($env:SHEET_FORGE_CI_TEST_PIN){
  python -m installer.verify_signed_update "$SetupB"
  if($LASTEXITCODE -ne 0){throw 'Signed updater verification failed'}
}
$hashes=@{}
foreach($p in @($canary,$inbox,$outside)){$hashes[$p]=(Get-FileHash -LiteralPath $p).Hash}
Invoke-Setup $SetupA $unknown 'desktopicon' 'reject-occupied' $false
Invoke-Setup $SetupA $data 'desktopicon' 'reject-data' $false
Invoke-Setup $SetupA $target 'desktopicon,startup' 'initial' $true
$a=Join-Path $target ("versions\$versionA\SheetForge.exe")
$b=Join-Path $target ("versions\$versionB\SheetForge.exe")
$launcher=Join-Path $target 'SheetForgeLauncher.exe'
Smoke $launcher
Smoke $a
if((Get-ItemProperty $key).Version -ne $versionA.ToString()){throw 'Initial registration incorrect'}
Assert-Link $menuLink $launcher
Assert-Link $desktopLink $launcher
Assert-Link $startupLink $launcher
$oldHash=(Get-FileHash $a).Hash
$junction=Join-Path $target 'unsafe-link'
New-Item -ItemType Junction -Path $junction -Target $unknown | Out-Null
Invoke-Setup $SetupB $target 'desktopicon' 'reject-junction' $false
[IO.Directory]::Delete($junction)
Invoke-Setup $SetupA $target 'desktopicon' 'reject-same' $false
Invoke-Setup $SetupB $target 'desktopicon' 'upgrade' $true
Smoke $launcher
Smoke $b
if((Get-ItemProperty $key).Version -ne $versionB.ToString()){throw 'Upgrade registration incorrect'}
if((Get-ItemProperty $key).PreviousVersion -ne $versionA.ToString()){throw 'Previous version not preserved'}
Assert-Link $menuLink $launcher
Assert-Link $desktopLink $launcher
if(Test-Path $startupLink){throw 'Deselected startup link remains'}
if((Get-FileHash $a).Hash -ne $oldHash){throw 'Old version changed'}
Smoke $a
Invoke-Setup $SetupA $target 'desktopicon' 'reject-downgrade' $false
# A missing staged candidate must not change active pointer.
Set-ItemProperty $key PendingVersion ($versionMissing.ToString())
$p=Start-Process -FilePath $launcher -ArgumentList '--activate' -Wait -PassThru
if($p.ExitCode -eq 0 -or (Get-ItemProperty $key).Version -ne $versionB.ToString()){throw 'Failed activation changed active version'}
Remove-ItemProperty $key PendingVersion
# Repair from a missing active EXE. No unattended modal GUI.
Rename-Item -LiteralPath $b -NewName 'SheetForge.disabled'
try {
  $p=Start-Process -FilePath $launcher -ArgumentList '--repair' -Wait -PassThru
  if($p.ExitCode -ne 0 -or (Get-ItemProperty $key).Version -ne $versionA.ToString()){throw 'Previous-version recovery failed'}
  Smoke $launcher
  if((Get-ItemProperty $key).VersionRank -ne $rankB){throw 'High water version rank lost'}
} finally {
  Rename-Item -LiteralPath (Join-Path (Split-Path $b) 'SheetForge.disabled') -NewName 'SheetForge.exe'
}
$uninstaller=Get-ChildItem $target -Filter 'unins*.exe' | Select-Object -First 1
if(!$uninstaller){throw 'No uninstaller'}
$p=Start-Process -FilePath $uninstaller.FullName -ArgumentList '/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART' -PassThru
if(!$p.WaitForExit(120000)){$p.Kill();throw 'Uninstall timeout'}
if($p.ExitCode -ne 0){throw 'Uninstall failed'}
foreach($item in @($a,$b,$launcher,$desktopLink,$menuLink,$startupLink)){if(Test-Path $item){throw 'Installed file/link remains'}}
if(Test-Path $key){if((Get-ItemProperty $key).InstallDir){throw 'Registration remains'}}
foreach($p in $hashes.Keys){if((Get-FileHash -LiteralPath $p).Hash -ne $hashes[$p]){throw 'Canary changed'}}
Write-Host 'Initial installation, newer-version upgrade, old version preservation, downgrade rejection, uninstall and canary preservation passed.'
){throw 'Invalid setup filename'}
  return [version]$Matches[1]
}
$versionA=Get-SetupVersion $SetupA
$versionB=Get-SetupVersion $SetupB
if($versionB -le $versionA -or $versionB.Build -ge 99){throw 'Invalid fixture versions'}
$versionMissing=[version]::new($versionB.Major,$versionB.Minor,($versionB.Build+1))
$rankB=$versionB.Major*10000+$versionB.Minor*100+$versionB.Build
$key='HKCU:\Software\Sheet Forge\Installer'
$data=Join-Path $env:LOCALAPPDATA 'Sheet Forge'
$target=Join-Path $env:LOCALAPPDATA 'Programs\Sheet Forge CI 日本語'
$unknown=Join-Path $env:LOCALAPPDATA 'Programs\Sheet Forge CI Occupied'
$desktopLink=Join-Path ([Environment]::GetFolderPath('DesktopDirectory')) 'Sheet Forge.lnk'
$menuLink=Join-Path ([Environment]::GetFolderPath('Programs')) 'Sheet Forge\Sheet Forge.lnk'
$startupLink=Join-Path ([Environment]::GetFolderPath('Startup')) 'Sheet Forge.lnk'
foreach($item in @($key,$data,$target,$unknown,$desktopLink,$menuLink,$startupLink)){
  if(Test-Path $item){throw 'Existing fixture; refusing to modify'}
}
function Invoke-Setup($setup,$dir,$tasks,$name,[bool]$ok){
  $log=Join-Path $PWD "$name.log"
  $args=@('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART','/LANG=japanese',('/DIR="'+$dir+'"'),('/TASKS="'+$tasks+'"'),('/LOG="'+$log+'"'))
  $p=Start-Process -FilePath $setup -ArgumentList $args -PassThru
  if(!$p.WaitForExit(120000)){$p.Kill();throw 'Setup timeout'}
  if(($p.ExitCode -eq 0) -ne $ok){if(Test-Path $log){Get-Content $log -Tail 40};throw "Unexpected setup exit $($p.ExitCode)"}
}
function Smoke($exe){
  if(!(Test-Path $exe)){throw 'Missing installed exe'}
  $p=Start-Process -FilePath $exe -ArgumentList '--self-test' -PassThru
  if(!$p.WaitForExit(60000)){$p.Kill();throw 'Smoke timeout'}
  if($p.ExitCode -ne 0){throw 'Smoke failed'}
}
Add-Type -TypeDefinition @'
using System;
using System.Text;
using System.Runtime.InteropServices;
using System.Runtime.InteropServices.ComTypes;
[ComImport, Guid("000214F9-0000-0000-C000-000000000046"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
public interface IForgeShellLinkW {
  [PreserveSig] int GetPath([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder path,int length,IntPtr findData,uint flags);
  void GetIDList(); void SetIDList(); void GetDescription(); void SetDescription();
  void GetWorkingDirectory(); void SetWorkingDirectory();
  [PreserveSig] int GetArguments([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder args,int length);
}
public static class ForgePaths {
  [DllImport("kernel32.dll", CharSet=CharSet.Unicode, SetLastError=true)]
  private static extern uint GetLongPathName(string shortPath, StringBuilder longPath, uint length);
  public static string[] ReadLink(string path) {
    object obj=Activator.CreateInstance(Type.GetTypeFromCLSID(new Guid("00021401-0000-0000-C000-000000000046")));
    try {
      ((IPersistFile)obj).Load(path,0);
      var link=(IForgeShellLinkW)obj;
      var target=new StringBuilder(32768);
      var args=new StringBuilder(32768);
      Marshal.ThrowExceptionForHR(link.GetPath(target,target.Capacity,IntPtr.Zero,4));
      Marshal.ThrowExceptionForHR(link.GetArguments(args,args.Capacity));
      return new[]{target.ToString(),args.ToString()};
    } finally { Marshal.FinalReleaseComObject(obj); }
  }
  public static string LongPath(string path) {
    var b=new StringBuilder(32768);
    uint n=GetLongPathName(path,b,(uint)b.Capacity);
    if(n==0 || n>=b.Capacity) return System.IO.Path.GetFullPath(path);
    return b.ToString();
  }
}
'@
function Assert-Link($path,$exe){
  if(!(Test-Path $path)){throw 'Missing shortcut'}
  $link=[ForgePaths]::ReadLink($path)
  $actual=[ForgePaths]::LongPath($link[0])
  $expected=[ForgePaths]::LongPath($exe)
  if($actual -ne $expected -or $link[1] -ne ''){throw "Incorrect shortcut: $path actual=[$actual] expected=[$expected] arguments=[$($link[1])]"}
}
New-Item -ItemType Directory -Path (Join-Path $data 'Data'),(Join-Path $data 'Updates'),$unknown -Force | Out-Null
$canary=Join-Path $data 'Data\fictional-preserve.txt'
$inbox=Join-Path $data 'Updates\fixture.txt'
$outside=Join-Path $unknown 'untouched.txt'
Set-Content $canary 'SYNTHETIC-DATA'
Set-Content $inbox 'SYNTHETIC-INBOX'
Set-Content $outside 'SYNTHETIC-UNRELATED'
if($env:SHEET_FORGE_CI_TEST_PIN){
  python -m installer.verify_signed_update "$SetupB"
  if($LASTEXITCODE -ne 0){throw 'Signed updater verification failed'}
}
$hashes=@{}
foreach($p in @($canary,$inbox,$outside)){$hashes[$p]=(Get-FileHash -LiteralPath $p).Hash}
Invoke-Setup $SetupA $unknown 'desktopicon' 'reject-occupied' $false
Invoke-Setup $SetupA $data 'desktopicon' 'reject-data' $false
Invoke-Setup $SetupA $target 'desktopicon,startup' 'initial' $true
$a=Join-Path $target 'versions\0.1.9\SheetForge.exe'
$b=Join-Path $target 'versions\0.1.10\SheetForge.exe'
$launcher=Join-Path $target 'SheetForgeLauncher.exe'
Smoke $launcher
Smoke $a
if((Get-ItemProperty $key).Version -ne $versionA.ToString()){throw 'Initial registration incorrect'}
Assert-Link $menuLink $launcher
Assert-Link $desktopLink $launcher
Assert-Link $startupLink $launcher
$oldHash=(Get-FileHash $a).Hash
$junction=Join-Path $target 'unsafe-link'
New-Item -ItemType Junction -Path $junction -Target $unknown | Out-Null
Invoke-Setup $SetupB $target 'desktopicon' 'reject-junction' $false
[IO.Directory]::Delete($junction)
Invoke-Setup $SetupA $target 'desktopicon' 'reject-same' $false
Invoke-Setup $SetupB $target 'desktopicon' 'upgrade' $true
Smoke $launcher
Smoke $b
if((Get-ItemProperty $key).Version -ne $versionB.ToString()){throw 'Upgrade registration incorrect'}
if((Get-ItemProperty $key).PreviousVersion -ne $versionA.ToString()){throw 'Previous version not preserved'}
Assert-Link $menuLink $launcher
Assert-Link $desktopLink $launcher
if(Test-Path $startupLink){throw 'Deselected startup link remains'}
if((Get-FileHash $a).Hash -ne $oldHash){throw 'Old version changed'}
Smoke $a
Invoke-Setup $SetupA $target 'desktopicon' 'reject-downgrade' $false
# A missing staged candidate must not change active pointer.
Set-ItemProperty $key PendingVersion '0.1.11'
$p=Start-Process -FilePath $launcher -ArgumentList '--activate' -Wait -PassThru
if($p.ExitCode -eq 0 -or (Get-ItemProperty $key).Version -ne $versionB.ToString()){throw 'Failed activation changed active version'}
Remove-ItemProperty $key PendingVersion
# Repair from a missing active EXE. No unattended modal GUI.
Rename-Item -LiteralPath $b -NewName 'SheetForge.disabled'
try {
  $p=Start-Process -FilePath $launcher -ArgumentList '--repair' -Wait -PassThru
  if($p.ExitCode -ne 0 -or (Get-ItemProperty $key).Version -ne $versionA.ToString()){throw 'Previous-version recovery failed'}
  Smoke $launcher
  if((Get-ItemProperty $key).VersionRank -ne 110){throw 'High water version rank lost'}
} finally {
  Rename-Item -LiteralPath (Join-Path (Split-Path $b) 'SheetForge.disabled') -NewName 'SheetForge.exe'
}
$uninstaller=Get-ChildItem $target -Filter 'unins*.exe' | Select-Object -First 1
if(!$uninstaller){throw 'No uninstaller'}
$p=Start-Process -FilePath $uninstaller.FullName -ArgumentList '/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART' -PassThru
if(!$p.WaitForExit(120000)){$p.Kill();throw 'Uninstall timeout'}
if($p.ExitCode -ne 0){throw 'Uninstall failed'}
foreach($item in @($a,$b,$launcher,$desktopLink,$menuLink,$startupLink)){if(Test-Path $item){throw 'Installed file/link remains'}}
if(Test-Path $key){if((Get-ItemProperty $key).InstallDir){throw 'Registration remains'}}
foreach($p in $hashes.Keys){if((Get-FileHash -LiteralPath $p).Hash -ne $hashes[$p]){throw 'Canary changed'}}
Write-Host 'Initial installation, newer-version upgrade, old version preservation, downgrade rejection, uninstall and canary preservation passed.'
