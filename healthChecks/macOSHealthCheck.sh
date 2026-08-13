#!/bin/bash

# print the OS Version
os_version=$(sw_vers -productVersion)

# fdesetup prints "FileVault is On." or "FileVault is Off."
fdesetup_output=$(fdesetup status 2>/dev/null || echo "")
if echo "$fdesetup_output" | grep -qi "is on"; then
    encryption="enabled"
elif echo "$fdesetup_output" | grep -qi "is off"; then
    encryption="disabled"
else
    encryption="unknown"
fi

hostname_out=$(hostname -s)

echo $os_version
echo $encryption
echo $hostname_out