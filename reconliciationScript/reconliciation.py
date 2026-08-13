#!/usr/bin/env python3
"""
Fleet reconciliation script.

Reads mdm_devices, idp_users, asset_register and identifies issues,
writing one row per finding to tickets_out.csv.
"""

import csv
import openpyxl
from datetime import date

TODAY = "2026-07-28"  # fixed per the task, never today's real date
today = date.fromisoformat(TODAY)

# --- Load each xlsx into a list of dicts (one dict per row) -----------------
# Same shape as csv.DictReader would give you: [{"device_serial": "...", ...}, ...]

def load_xlsx(path):
    wb = openpyxl.load_workbook(path, data_only=True)
    ws = wb.active
    rows = list(ws.iter_rows(values_only=True))
    header = rows[0]
    return [dict(zip(header, row)) for row in rows[1:]]


mdm = load_xlsx("mdm_devices.xlsx")
idp = load_xlsx("idp_users.xlsx")
asset = load_xlsx("asset_register.xlsx")

print(f"Loaded {len(mdm)} MDM devices, {len(idp)} IdP users, {len(asset)} asset rows")

# --- Normalization helpers ---------------------------------------------------
# The asset register is the messy source: mixed casing/whitespace on emails,
# serials, and status values. We normalize a value ONLY for comparison
# purposes and keep the raw value for anything we print in a ticket.

def norm_email(value):
    return (value or "").strip().lower()

def norm_serial(value):
    return (value or "").strip().upper()


# --- Build lookups ------------------------------------------------------------

idp_by_email = {}
for row in idp:
    idp_by_email[norm_email(row["email"])] = row

# asset_by_serial holds a LIST per serial, because duplicates are real data
# (we found 4 duplicated serials in the actual register).
asset_by_serial = {}
for row in asset:
    serial = norm_serial(row["serial_number"])
    asset_by_serial.setdefault(serial, []).append(row)

mdm_by_serial = {norm_serial(row["device_serial"]): row for row in mdm}

findings = []  # every check appends here; ticket_id is assigned once, at write time

# --- Check 1: offboarded/suspended user, device still enrolled -------------
check1_count = 0
for device in mdm:
    email = norm_email(device["assigned_user_email"])
    user = idp_by_email.get(email)
    if user is not None and user["status"] != "active":
        findings.append({
            "severity": "P1",
            "category": "offboarded-active-device",
            "device_serial": device["device_serial"],
            "user_email": email,
            "title": "Active device assigned to offboarded user",
            "description": (
                f"Device {device['device_serial']} is still MDM-enrolled and "
                f"assigned to {email}, whose IdP status is '{user['status']}'."
            ),
            "recommended_action": "Suspend MDM enrollment and confirm device return/wipe.",
        })
        check1_count += 1
print(f"Check 1 (offboarded-active-device): {check1_count} findings")

# --- Check 2: stale check-in (>30 days before TODAY) ------------------------
check2_count = 0
for device in mdm:
    checkin_date_str = device["last_check_in"].split("T")[0]
    checkin_date = date.fromisoformat(checkin_date_str)
    days_since = (today - checkin_date).days
    if days_since > 30:
        findings.append({
            "severity": "P2",
            "category": "stale-checkin",
            "device_serial": device["device_serial"],
            "user_email": norm_email(device["assigned_user_email"]),
            "title": "Device has not checked in for over 30 days",
            "description": (
                f"Device {device['device_serial']} last checked in on "
                f"{checkin_date_str}, {days_since} days before {TODAY}."
            ),
            "recommended_action": "Contact the assigned user to confirm device status.",
        })
        check2_count += 1
print(f"Check 2 (stale-checkin): {check2_count} findings")

# --- Check 3: disk encryption disabled --------------------------------------
check3_count = 0
for device in mdm:
    if device["filevault_enabled"] is False:
        findings.append({
            "severity": "P1",
            "category": "encryption-disabled",
            "device_serial": device["device_serial"],
            "user_email": norm_email(device["assigned_user_email"]),
            "title": "Disk encryption disabled",
            "description": (
                f"Device {device['device_serial']} does not have FileVault "
                f"enabled, per the MDM export."
            ),
            "recommended_action": "Enable FileVault and confirm compliance via MDM policy.",
        })
        check3_count += 1
print(f"Check 3 (encryption-disabled): {check3_count} findings")

# --- Check 4: register gaps, both directions --------------------------------
# In MDM but missing from the register: an enrolled, active device nobody is
# tracking in inventory -> P2 (accountability gap on a live device).
# In the register but missing from MDM: usually a stale/retired asset row
# that was never cleaned up -> P3 (lower urgency, not an active device).

check4_count = 0
mdm_serials = set(mdm_by_serial.keys())
asset_serials = set(asset_by_serial.keys())

for serial in sorted(mdm_serials - asset_serials):
    device = mdm_by_serial[serial]
    findings.append({
        "severity": "P2",
        "category": "register-gap",
        "device_serial": device["device_serial"],
        "user_email": norm_email(device["assigned_user_email"]),
        "title": "Device enrolled in MDM but missing from asset register",
        "description": (
            f"Device {device['device_serial']} is actively MDM-enrolled but "
            f"has no matching entry in the asset register."
        ),
        "recommended_action": "Add the device to the asset register with correct owner and dates.",
    })
    check4_count += 1

for serial in sorted(asset_serials - mdm_serials):
    rows = asset_by_serial[serial]
    row = rows[0]
    findings.append({
        "severity": "P3",
        "category": "register-gap",
        "device_serial": row["serial_number"],
        "user_email": norm_email(row["owner_email"]),
        "title": "Asset register entry has no corresponding MDM device",
        "description": (
            f"Asset register serial {row['serial_number']} (asset tag "
            f"{row['asset_tag']}) does not appear in the MDM export. Likely "
            f"a retired or never-enrolled device."
        ),
        "recommended_action": "Confirm device status and retire or enroll the record accordingly.",
    })
    check4_count += 1

print(f"Check 4 (register-gap): {check4_count} findings")

# --- Check 5: register duplicates and owner conflicts -----------------------
# For each serial that has more than one asset-register row: if the owner
# is consistent across rows, it's a harmless duplicate (e.g. a hostname
# rename that produced a second row) -> flag for cleanup, don't auto-merge.
# If owners disagree across rows, or the register's owner disagrees with
# who MDM says the device is assigned to, that's a real conflict a human
# needs to resolve -> we never guess which source is "right".

check5_count = 0
for serial, rows in asset_by_serial.items():
    owners = {norm_email(r["owner_email"]) for r in rows}

    if len(rows) > 1:
        if len(owners) == 1:
            findings.append({
                "severity": "P3",
                "category": "register-conflict",
                "device_serial": rows[0]["serial_number"],
                "user_email": norm_email(rows[0]["owner_email"]),
                "title": "Duplicate asset register entries",
                "description": (
                    f"Serial {rows[0]['serial_number']} appears {len(rows)} times "
                    f"in the asset register with consistent owner "
                    f"({rows[0]['owner_email']}). Likely a stale duplicate row."
                ),
                "recommended_action": "Merge duplicate rows during data cleanup.",
            })
        else:
            findings.append({
                "severity": "P3",
                "category": "register-conflict",
                "device_serial": rows[0]["serial_number"],
                "user_email": "",
                "title": "Asset register has conflicting owners for one device",
                "description": (
                    f"Serial {rows[0]['serial_number']} appears {len(rows)} times "
                    f"in the asset register with different owners: "
                    f"{', '.join(sorted(o for o in owners if o))}."
                ),
                "recommended_action": "Manually review and confirm the correct owner.",
            })
        check5_count += 1

    # Owner disagreement vs MDM's assigned user (only check when the register
    # isn't already duplicated for this serial, to avoid double-flagging).
    elif serial in mdm_by_serial:
        mdm_owner = norm_email(mdm_by_serial[serial]["assigned_user_email"])
        register_owner = norm_email(rows[0]["owner_email"])
        if register_owner and mdm_owner and register_owner != mdm_owner:
            findings.append({
                "severity": "P3",
                "category": "register-conflict",
                "device_serial": rows[0]["serial_number"],
                "user_email": register_owner,
                "title": "Asset register owner disagrees with MDM assigned user",
                "description": (
                    f"Serial {rows[0]['serial_number']}: asset register lists "
                    f"owner {rows[0]['owner_email']}, but MDM assigns this "
                    f"device to {mdm_by_serial[serial]['assigned_user_email']}."
                ),
                "recommended_action": "Confirm current owner with IT/People team and update the register.",
            })
            check5_count += 1

print(f"Check 5 (register-conflict): {check5_count} findings")

# --- Write findings to tickets_out.csv --------------------------------------

def write_tickets(findings, path="tickets_out.csv"):
    fieldnames = [
        "ticket_id", "severity", "category", "device_serial",
        "user_email", "title", "description", "recommended_action",
    ]
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for i, finding in enumerate(findings, start=1):
            finding["ticket_id"] = f"TKT-{i:03d}"
            writer.writerow(finding)
    print(f"Wrote {len(findings)} tickets to {path}")


write_tickets(findings)