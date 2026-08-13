#!/bin/bash
# print the OS Version
os_version=$(grep '^VERSION_ID=' /etc/os-release | cut -d'"' -f2)

# lsblk lists block devices; TYPE "crypt" means a LUKS-encrypted volume is unlocked
if lsblk -o TYPE 2>/dev/null | grep -qi "crypt"; then
    encryption="enabled"
else
    encryption="disabled"
fi

hostname_out=$(hostname -s)
echo $os_version
echo $encryption
echo $hostname_out