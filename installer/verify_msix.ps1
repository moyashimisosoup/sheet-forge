# Disposable CI runner only: pack, sign with the ephemeral CI certificate, install, start and remove the Store layout.
param([Parameter(Mandatory=$true)][string]$App,[Parameter(Mandatory=$true)][string]$Thumbprint)
$ErrorActionPreference='Stop'
if($env:GITHUB_ACTIONS -ne 'true'){throw 'CI only'}
if($Thumbprint -notmatch '^[A-Fa-f0-9]{40}$'){throw 'CI certificate required'}
$name='SheetForge.CiOnly'
$subject=(Get-Item -LiteralPath "Cert:\CurrentUser\My\$Thumbprint").Subject
if(!$env:SF_NAME -or !$env:SF_VERSION -or $env:SF_CHANNEL -notin @('stable','evaluation')){throw 'Name, version and channel required'}
# The stable title is exact, so a leftover evaluation notice fails here.
$title=if($env:SF_CHANNEL -ceq 'stable'){"$env:SF_NAME $env:SF_VERSION"}else{"$env:SF_NAME ${env:SF_VERSION}?*"}
$work=Join-Path $env:RUNNER_TEMP 'sheetforge-msix'
New-Item -ItemType Directory $work | Out-Null
$msix="$work\SheetForge.msix"
./installer/pack-msix.ps1 -App $App -Out $msix -Name $name -Publisher $subject -DisplayPublisher 'Sheet Forge CI' -Work $work
if(!(Test-Path "$work\layout\resources.pri")){throw 'Missing resource index'}
$sign=Get-ChildItem (Join-Path ${env:ProgramFiles(x86)} 'Windows Kits\10\bin') -Filter signtool.exe -Recurse | Where-Object {$_.FullName -match '\\x64\\signtool\.exe$'} | Sort-Object FullName -Descending | Select-Object -First 1
if(!$sign){throw 'signtool unavailable'}
& $sign.FullName sign /sha1 $Thumbprint /s My /fd SHA256 $msix
if($LASTEXITCODE -ne 0){throw 'Package signing failed'}
Add-AppxPackage -Path $msix
$package=Get-AppxPackage -Name $name
if(!$package){throw 'Package not installed'}
try{
  # The self test runs inside the package and insists on the package identity.
  $result="$work\result.txt"
  $exe=Join-Path $package.InstallLocation 'SheetForge.exe'
  $script="$work\inside.ps1"
  "`$p=Start-Process -FilePath '$exe' -ArgumentList '--self-test','packaged' -PassThru -Wait; Set-Content -LiteralPath '$result' `$p.ExitCode" | Set-Content $script -Encoding utf8
  Invoke-CommandInDesktopPackage -PackageFamilyName $package.PackageFamilyName -AppId SheetForge -Command 'powershell.exe' -Args "-NoProfile -ExecutionPolicy Bypass -File `"$script`"" -PreventBreakaway
  $limit=(Get-Date).AddSeconds(180)
  while(!(Test-Path $result) -and (Get-Date) -lt $limit){Start-Sleep -Milliseconds 500}
  if(!(Test-Path $result)){throw 'Packaged self test did not finish'}
  Start-Sleep -Milliseconds 500
  $code=(Get-Content $result -Raw).Trim()
  if($code -ne '0'){throw "Packaged self test failed: $code"}
  # Start it the way a user does, from the Start menu entry.
  Start-Process explorer.exe "shell:AppsFolder\$($package.PackageFamilyName)!SheetForge"
  $limit=(Get-Date).AddSeconds(90);$window=$null
  while(!$window -and (Get-Date) -lt $limit){
    Start-Sleep -Milliseconds 500
    $window=Get-Process SheetForge -ErrorAction SilentlyContinue | Where-Object {$_.Path -eq $exe -and $_.MainWindowTitle -clike $title} | Select-Object -First 1
  }
  if(!$window){throw 'Packaged app did not open its window'}
  $window.CloseMainWindow() | Out-Null
  if(!$window.WaitForExit(30000)){throw 'Packaged app did not close'}
  Write-Host "MSIX verified: $($package.PackageFullName) $((Get-Item $msix).Length) bytes"
}finally{
  Get-Process SheetForge -ErrorAction SilentlyContinue | Where-Object {$_.Path -eq $exe} | Stop-Process -Force
  Remove-AppxPackage -Package $package.PackageFullName
}
if(Get-AppxPackage -Name $name){throw 'Package not removed'}
