param([Parameter(Mandatory=$true)][string]$Executable)
$ErrorActionPreference='Stop'
$exe=(Resolve-Path -LiteralPath $Executable).Path
$name="SheetForge-CI-"+[Guid]::NewGuid().ToString('N')
try {
    New-NetFirewallRule -Name $name -DisplayName 'Sheet Forge synthetic offline acceptance' -Direction Outbound -Action Block -Program $exe -Profile Any -Enabled True | Out-Null
    $active=Get-NetFirewallRule -Name $name -PolicyStore ActiveStore
    if($active.Enabled -ne 'True' -or $active.Action -ne 'Block' -or $active.Direction -ne 'Outbound'){throw 'Outbound block not active'}
    if(($active | Get-NetFirewallApplicationFilter).Program -ne $exe){throw 'Wrong blocked executable'}
    $profiles=Get-NetFirewallProfile -PolicyStore ActiveStore
    foreach($connection in Get-NetConnectionProfile){
        $profile=if($connection.NetworkCategory -eq 'DomainAuthenticated'){'Domain'}else{[string]$connection.NetworkCategory}
        if(!($profiles | Where-Object {$_.Name -eq $profile -and $_.Enabled -eq 'True'})){throw 'Active firewall profile disabled'}
    }
    Write-Host 'Verified executable-specific outbound firewall block'
    $proc=Start-Process -FilePath $exe -ArgumentList '--self-test' -PassThru
    if(!$proc.WaitForExit(120000)){$proc.Kill();throw 'Offline smoke timeout'}
    if($proc.ExitCode -ne 0){throw "Offline smoke failed: $($proc.ExitCode)"}
} finally {
    Remove-NetFirewallRule -Name $name -ErrorAction SilentlyContinue
}
