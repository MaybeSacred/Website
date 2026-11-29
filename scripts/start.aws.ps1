#requires -Version 7.3
param (
    [string]$Server = "ubuntu@ec2-18-222-225-56.us-east-2.compute.amazonaws.com",
    [string]$IdentityFile = "",
    [ValidatePattern('^[a-zA-Z0-9._/-]+$')]
    [string]$Python = "python3.13"
)
$ErrorActionPreference = "Stop"
$PSNativeCommandUseErrorActionPreference = $true
$sshOptions = @("-o", "BatchMode=yes")
if ($IdentityFile) { $sshOptions += @("-i", $IdentityFile) }
ssh @sshOptions $Server "sh /var/nginx/scripts/start.aws.sh '$Python'"
