# Build an unsigned Microsoft Store package. The Store signs it after certification.
# Identity values: Partner Center > Product identity. They are public, not secrets.
param([Parameter(Mandatory=$true)][string]$App,[Parameter(Mandatory=$true)][string]$Out,[Parameter(Mandatory=$true)][string]$Name,
  [Parameter(Mandatory=$true)][string]$Publisher,[Parameter(Mandatory=$true)][string]$DisplayPublisher,[Parameter(Mandatory=$true)][string]$Work)
$ErrorActionPreference='Stop'
if(Test-Path -LiteralPath $Out){throw 'Output exists'}
$sdk=Get-ChildItem (Join-Path ${env:ProgramFiles(x86)} 'Windows Kits\10\bin') -Directory | Where-Object {Test-Path "$($_.FullName)\x64\makeappx.exe"} | Sort-Object Name -Descending | Select-Object -First 1
if(!$sdk){throw 'Windows SDK unavailable'}
$bin=Join-Path $sdk.FullName 'x64'
$layout=Join-Path $Work 'layout'
python tools/msix.py $App $layout --name $Name --publisher $Publisher --display-publisher $DisplayPublisher
if($LASTEXITCODE -ne 0){throw 'Layout failed'}
# Index the logos only. Indexing the whole app folder would treat its data files as resources.
$index=Join-Path $Work 'index'
New-Item -ItemType Directory $index | Out-Null
Copy-Item "$layout\Assets" $index -Recurse
Copy-Item "$layout\AppxManifest.xml" $index
& "$bin\makepri.exe" createconfig /cf "$Work\priconfig.xml" /dq ja-JP /pv 10.0.0 /o | Out-Null
if($LASTEXITCODE -ne 0){throw 'makepri config failed'}
& "$bin\makepri.exe" new /pr $index /cf "$Work\priconfig.xml" /mn "$index\AppxManifest.xml" /of "$layout\resources.pri" /o | Select-Object -Last 2
if($LASTEXITCODE -ne 0){throw 'makepri failed'}
& "$bin\makeappx.exe" pack /d $layout /p $Out /h SHA256 | Select-Object -Last 1
if($LASTEXITCODE -ne 0){throw 'makeappx failed'}
