# print the OS Version
$os_version = (Get-CimInstance Win32_OperatingSystem).Version

# BitLocker status on the system drive (usually C:)
$bitlocker = Get-BitLockerVolume -MountPoint $env:SystemDrive
if ($bitlocker.ProtectionStatus -eq "On") {
    $encryption = "enabled"
} else {
    $encryption = "disabled"
}

$hostname_out = $env:COMPUTERNAME

Write-Output $os_version
Write-Output $encryption
Write-Output $hostname_out