# Fleet Reconciliation — Endpoint Engineering Take-Home

## What this is

Lumo has ~200 laptops tracked across three sources of inconsistent data:
`mdm_devices` (high trust for device state), `idp_users` (high trust for
identity), and `asset_register` (low trust, manually maintained). This
project has two independent parts:

1. **Local health check** (`healthChecks/`) — runs locally, reports OS
   version, disk encryption status, and hostname. Standalone; doesn't touch
   the fleet data.
2. **Reconciliation script** (`reconliciationScript/`) — reads the three
   provided files, runs five checks, writes `tickets_out.csv`.

**Authority hierarchy:** MDM is authoritative for device state, IdP for
identity, the asset register for neither — conflicts involving it are
flagged for a human, never auto-resolved.

**Join keys:** device serial for device-level checks, email for identity
checks — not one merged table, since the register has genuine duplicate
serials that a single-key merge would either drop or double-count.

## File structure

```
Reconciliation/
├── README.md
├── tickets_out.csv
├── healthChecks/
│   ├── macOSHealthCheck.sh
│   ├── linuxHealthCheck.sh
│   └── WindowsHealthCheck.ps1
└── reconliciationScript/
    ├── reconicliationRun.sh
    ├── reconliciation.py
    ├── mdm_devices.xlsx
    ├── idp_users.xlsx
    └── asset_register.xlsx
```

## The five checks

| # | Check | Severity | Why |
|---|---|---|---|
| 1 | Offboarded/suspended user, device still enrolled | P1 | Confirmed security exposure |
| 2 | No MDM check-in in >30 days | P2 | Signal, not confirmed exposure |
| 3 | Disk encryption disabled | P1 | Confirmed security exposure |
| 4a | In MDM, missing from register | P2 | Live device untracked |
| 4b | In register, missing from MDM | P3 | Likely stale/retired row |
| 5 | Duplicate register rows / owner conflicts | P3 | Data hygiene, needs human review |

One ticket per device per issue (no aggregation). Emails/serials are
normalized (trimmed, cased) for comparison only — raw values stay in ticket
text.

## Results on the provided data

```
Loaded 200 MDM devices, 206 IdP users, 201 asset rows
Check 1 (offboarded-active-device): 6
Check 2 (stale-checkin): 9
Check 3 (encryption-disabled): 7
Check 4 (register-gap): 13
Check 5 (register-conflict): 9
Wrote 44 tickets to tickets_out.csv
```

13 P1 tickets (offboarded + unencrypted) are the priority. Of the 9
register-conflicts, 5 are cases where the register actively disagrees with
MDM on ownership — worth a manual pass before trusting the register for
anything else.

## Running the tool

Requires `openpyxl` to parse the `.xlsx` files.

**Mac/Linux** — run the wrapper from inside `reconliciationScript/`; it
checks for `openpyxl` and installs it automatically if missing:
```
cd reconliciationScript
./reconicliationRun.sh
```

**Windows** — the equivalent health check is `WindowsHealthCheck.ps1`,
run from PowerShell:
```
.\WindowsHealthCheck.ps1
```
May require `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass`
if script execution is disabled by default.

## What I'd do with more time

- Replace the standalone local health checks with a poll of Jamf's API for the whole fleet. 
- Jamf already runs an agent on every enrolled Mac and exposes the same data (OS version, FileVault status, last check-in)
- Pulling that for all managed devices might could replace the health checks to make it useable with the reconciliation 
- Lock commands can be issues to computers with terminated users, mitigating risk and perhaps lowering severity 
- For Linux, depending on the management solution in place, a similar approach could be a script or scheduled task uploading device state to a central location. 
- If Windows is managed by Entra then perhaps polling Microsoft Graph API for that info would be the way to go