# Disposable CI runner only: pack, sign with the ephemeral CI certificate, install, start and remove the Store layout.
param([Parameter(Mandatory=$true)][string]$App,[Parameter(Mandatory=$true)][string]$Thumbprint)
$ErrorActionPreference='Stop'
if($env:GITHUB_ACTIONS -ne 'true'){throw 'CI only'}
if($Thumbprint -notmatch '^[A-Fa-f0-9]{40}$'){throw 'CI certificate required'}
$name='SheetForge.CiOnly'
$subject=(Get-Item -LiteralPath "Cert:\CurrentUser\My\$Thumbprint").Subject
$work=Join-Path $env:RUNNER_TEMP 'sheetforge-msix'
New-Item -ItemType Directory $work | Out-Null
python tools/msix.py $App "$work\layout" --name $name --publisher $subject --display-publisher 'Sheet Forge CI'
if($LASTEXITCODE -ne 0){throw 'Layout failed'}
$tools=Get-ChildItem (Join-Path ${env:ProgramFiles(x86)} 'Windows Kits\10\bin') -Directory | Where-Object {Test-Path "$($_.FullName)\x64\makeappx.exe"} | Sort-Object Name -Descending | Select-Object -First 1
if(!$tools){throw 'Windows SDK unavailable'}
$msix="$work\SheetForge.msix"
& "$($tools.FullName)\x64\makeappx.exe" pack /d "$work\layout" /p $msix /h SHA256 | Select-Object -Last 3
if($LASTEXITCODE -ne 0){throw 'makeappx failed'}
& "$($tools.FullName)\x64\signtool.exe" sign /sha1 $Thumbprint /s My /fd SHA256 $msix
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
    $window=Get-Process SheetForge -ErrorAction SilentlyContinue | Where-Object {$_.Path -eq $exe -and $_.MainWindowTitle -like 'Sheet Forge*'} | Select-Object -First 1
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
