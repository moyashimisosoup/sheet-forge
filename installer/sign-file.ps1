param([Parameter(Mandatory=$true)][string]$File)
$ErrorActionPreference='Stop'
$path=(Resolve-Path -LiteralPath $File).Path
$thumb=$env:SHEET_FORGE_SIGN_THUMBPRINT
if($thumb -notmatch '^[A-Fa-f0-9]{40}$'){throw 'Missing signing certificate selector'}
$cert=Get-Item -LiteralPath "Cert:\CurrentUser\My\$thumb"
if(!$cert.HasPrivateKey){throw 'Signing certificate has no private key'}
$sha=[Security.Cryptography.SHA256]::Create()
try{$pin=[BitConverter]::ToString($sha.ComputeHash($cert.RawData)).Replace('-','').ToLowerInvariant()}finally{$sha.Dispose()}
if($pin -ne $env:SHEET_FORGE_EXPECTED_PIN){throw 'Signing certificate pin mismatch'}
if($env:SHEET_FORGE_SIGN_MODE -eq 'ci'){
  $s=Set-AuthenticodeSignature -LiteralPath $path -Certificate $cert -HashAlgorithm SHA256
}else{
  if($env:SHEET_FORGE_SIGN_MODE -ne 'release'){throw 'Signing mode not authorized'}
  $root=Join-Path ${env:ProgramFiles(x86)} 'Windows Kits\10\bin'
  $sign=Get-ChildItem $root -Filter signtool.exe -Recurse | Where-Object {$_.FullName -match '\\x64\\signtool\.exe$'} | Sort-Object FullName -Descending | Select-Object -First 1
  if(!$sign){throw 'Windows SDK signtool unavailable'}
  & $sign.FullName sign /sha1 $thumb /s My /fd SHA256 /tr 'http://timestamp.digicert.com' /td SHA256 $path
  if($LASTEXITCODE -ne 0){throw 'Signing failed'}
  $s=Get-AuthenticodeSignature -LiteralPath $path
  if(!$s.TimeStamperCertificate){throw 'Missing trusted timestamp'}
}
if($s.Status -ne 'Valid'){throw "Signature status: $($s.Status)"}
if($s.SignerCertificate.Thumbprint -ne $thumb){throw 'Unexpected signer'}
