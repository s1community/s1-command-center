<h1 align="center">🛡️ S1 Command Center</h1>

<p align="center">
  <strong>A professional GUI tool for SentinelOne console management, backup, restore, migration, and many more console-related actions.</strong>
</p>

<p align="center">
  <a href="https://github.com/s1community/s1-command-center/releases/latest">
    <img src="https://img.shields.io/badge/%E2%AC%87%EF%B8%8F_Download-macOS_%26_Windows-00b894?style=for-the-badge&logo=github&logoColor=white" alt="Download"/>
  </a>
</p>

<p align="center">
  <a href="#features">Features</a> •
  <a href="#installation">Installation</a> •
  <a href="#quick-start">Quick Start</a> •
  <a href="#backup--restore">Backup & Restore</a> •
  <a href="#troubleshooting">Troubleshooting</a> •
  <a href="#architecture">Architecture</a> •
  <a href="#changelog">Changelog</a> •
  <a href="#license">License</a>
</p>

---

## Overview

**S1 Command Center** is a desktop application built for SentinelOne engineers and administrators to manage, migrate, and audit SentinelOne console configurations. It provides a visual interface for operations that typically require CLI tools or direct API calls.

Built with Python and CustomTkinter, it delivers a modern UI with **light & dark themes**, real-time progress tracking, detailed reporting, and full audit trails.

## Features

### Console Management
- **Dual Console Connections** — Connect to SOURCE and DESTINATION consoles simultaneously
- **Paste from Ticket** — One-click import of migration ticket fields into all pages
- **Auto-connect** — Automatically reconnects to saved consoles on startup
- **Reset All** — Clear all fields and start a fresh migration in one click
- **Settings Page** — A ⚙ Settings panel (sidebar footer) for theme (Light / Dark / System), UI scale, start-in-fullscreen, OUTPUT-console-on-launch, default snapshot-first, OS-keychain storage, and default ignore-SSL; preferences persist across restarts **and app updates**

### Migration Guide
The steps of a migration follow you instead of waiting on a page of their own:
- **Sidebar progress** — the MIGRATION pages are listed in the order the work happens, each marked ✓ done, ● next, ! needs a look or … still running, under an *N of 9* bar and a card naming the next step (**Go ▸**, **Mark done**). **All 9 steps** opens the checklist
- **Next-step strip** — above every migration page: what to do next and which button does it; **Show me** lights the button up
- **Hand-offs** — when a step finishes, a toast says so and names the next one; a failed pre-flight or a stopped restore says what to do instead
- **Running means running** — a backup, check, restore or validation still in progress shows *RUNNING*, never done, and the guide moves on by itself when it finishes
- **Warnings before the risky steps** — once per migration, before restoring without Pre-flight or Preview, or migrating agents before Validation (never for Unattended, Resume, scheduled or site-token-file runs)
- **Kept per migration** — progress is stored per SOURCE → DESTINATION pair in `~/.s1-command-center/migration_guide.json` (owner-only, no tokens), so it survives a restart; **Start over…** for the next wave

### Backup
- **Full Configuration Backup** — Captures policies, exclusions, blocklist, firewall rules, device control, STAR rules, tags, threat intel, settings, and more
- **26 Element Types** — Comprehensive coverage of all SentinelOne configuration elements
- **Scope Filtering** — Backup specific accounts, sites, or groups by name
- **Level Selection** — Choose to backup Global, Accounts, Sites, and/or Groups
- **Collapsible Elements** — Select exactly which elements to include
- **Live Progress, site by site** — A card per site with its own count and bar, groups numbered within their site, and live status for each node
- **Timer & Progress Bar** — Track backup duration and completion
- **Stop Button** — Cancel a running backup at any time

### Restore
- **Three guided steps** — **1 Backup file → 2 What to restore → 3 Restore**, each with a badge that turns ✓ when it's done (or ! when something needs fixing). The next thing to do is the only filled button; Stop/Skip appear only while a restore runs and the results buttons only after one. A live line under the scope fields says exactly what will be restored (`Site: FAO-TEST · with its account: FAO — 4 of 7 backup node(s)`), and the button counts it: **▶ Restore 4 nodes**. Element choices, renaming and defaults & licenses sit under **More options**
- **Smart Auto-load** — Automatically loads the latest backup file, passing over restore reports and other JSON that isn't a backup
- **Backup-file check** — A restore report or any other non-backup JSON is turned away in plain words ("This is a restore report, not a backup") instead of failing with a Python error
- **Restore exactly what you name** — Put one or several sites in the Site field (or tick them with **Choose…**, which lists the sites in the loaded backup) and only those sites and their groups are restored, plus their account when **Accounts** is ticked. No other site or account is resolved, listed or written; a name that isn't in the backup stops the restore before anything is touched, and the confirmation shows the exact scope
- **Compare with destination** (step 2) — Every account, site and group the restore touches, as a tree beside what the destination has in the same place: *✓ exists* (restored into it), *+ will be created* (from the backup file), *≈ other case* (the exact-name restore would miss it) or *✕ skipped* (name held by an expired or deleted account, parent missing, level not ticked) — with the reason, every destination scope in that place and the backup scope already restoring into each, **Needs a look / All / Renamed** filters and a search over both sides. Rename backup scopes to match an existing destination scope (or to a new name) before restoring; a name another backup scope already uses is refused. Renames change the loaded backup only, never the file or the console. When the destination has no accounts it says so plainly: *this restore will create everything from the backup file*
- **Rename in the backup** (More options) — Rename accounts, sites, or groups in the backup before restoring
- **Account-name guard** — Warns before restoring if the backup's account name isn't on the destination console and offers to open **Compare with destination**, so you don't accidentally create a brand-new account. When the destination has no accounts at all, the confirmation says the restore creates everything from the backup file
- **Unattended** — A switch next to the Restore button: the run creates missing accounts and answers every prompt itself. You still confirm once before it starts
- **Auto Target Context** — Automatically sets the restore target on start
- **SKU Mismatch Detection** — Detects license bundle conflicts and offers to fix them automatically
- **Duplicate Detection** — Identifies existing items and skips them (exclusions, blocklist, hashes, STAR rules, filters)
- **Auto-create Sites & Groups** — Automatically creates missing sites and groups on the destination
- **Group Ranking** — Preserves group priority order after restore
- **Expired STAR Rules** — Automatically extends expired rule dates
- **Expired/Deleted Skip** — Skips expired or deleted sites and accounts
- **Progress, site by site** — A card per site with a done/total count and bar, groups numbered 1, 2, 3 within their site, a status line naming the site and group being restored, fold/unfold and **Show failed only**
- **Detailed Error Reporting** — Shows exact API errors for every failed item

### Agent Migration
Moves the agents themselves between consoles, so each source group's endpoints land in the **same-named** group on the destination, using that group's own registration token — or, when nobody has API access to the destination, the site tokens a partner sends in a sheet. One screen, three steps; the next thing to do is always the only filled button.

- **1 · What to move** — Accounts and sites (blank = everything, **Choose…** to tick them from a list) and where they go: the **Destination console** or a **Site-token file**. The line underneath says exactly what will happen, or what is missing
- **2 · Check** — Reads both sides and lists every source group beside the destination group it lands in. **Nothing is sent.** Only the destination accounts — and sites, when you name some — whose names match your source scope are read, so moving one account out of sixty reads one. Anything that can't migrate says why. **Fix names** shows the source as an account › site › group tree next to what the destination has in the same place, with search and filters. Select a scope to see why it didn't pair, every destination scope there and what it already pairs with, and whether the name exists elsewhere on the destination. A scope that's already paired can't be taken, and a name typed by hand is flagged when the destination read didn't include it. Fixes are re-applied every time the destination is read again
- **3 · Migrate** — The button names how many agents it moves, and only the rows the check marked ready are sent, each group with its own token. **Every machine is listed as it goes**, with the console's own reason when one doesn't make it
- **A stale plan can't run** — Change what to move or where it goes and step 3 locks until you check again; after a run, **Check again** shows what's left before anything else can be sent
- **Site-token file** — Load the partner's sheet (CSV, TSV or Excel) or paste its two columns; a destination map saved earlier (.json) works too. Each source site pairs with the file row of the same name. Nothing is guessed: a name that matches in more than one place is refused, so is a token for the source console itself, and every row that can't be used says why (**View rows**). When the file spells a site differently (`shira-telecom` for *Shira Telecom*), **✎ Pair sites** lets you choose its row from the file — closest names first, the same name spelt differently on top, also when you chose a single site — and a row's token goes to one site only
- **Per-agent confirmation** — The move endpoint only replies with a count, so each agent is read back afterwards; that's what turns "the console accepted 400" into *moved*, *pending* or *failed* per machine
- **Pick scopes from a list** — **Choose…** on the account and site fields lets you tick what you want instead of hunting for ids to paste. Built for big consoles: the search runs **on the console**, one bounded page at a time, so a tenant with thousands of sites opens as fast as one with five. Ticks survive searching, and the site list is narrowed to whichever accounts you picked
- **Results in tabs** — **Plan** (everything / will migrate / can't migrate / already done; click a row for the full reason), **Agents** (moved / pending / failed), **API calls** (the requests going out and what came back, tokens masked) and **Status report**. The lists draw from a fixed pool of 60 rows, so a 5,000-agent run builds no more widgets than a 50-agent one
- **Remembers the plan** — Reopening the app restores the last check, with its age, when it was made for the same two consoles. The destination read behind it is kept owner-only because it holds registration tokens; the plan cache never does
- **No dry-run switch** — Step 2 physically cannot move anything, and step 3's button names the number of agents it is about to move
- **Scheduling** — Arm a live run for a chosen date and time
- **Full HTML report** — Every export (match plan, live run, status) writes a polished, self-contained HTML report: stat cards, source/destination info, colour-coded status badges, a *did-not-migrate* section with the console's own reason per machine, and the complete agent list. Excel, flat CSV and JSON come from the same **Export** button
- **Migration status report** — Counts per console-migration status and decommissioned agents. An opt-in **Include passphrases** switch fetches each agent's uninstall passphrase from the source — it warns (and asks to confirm) that this is one API call per agent (slow on a large scope), that **SentinelOne records every fetch in the source console's activity log**, and that the exported report becomes sensitive

### Reports
- **📊 Full migration report** — After a restore, one interactive, self-contained HTML file covering the whole migration in tabs: **Overview** (verdict, success rate, clickable headline numbers, charts, key findings, timeline, copy-ready summary), **Backup** (file and SHA-256, timing, operator, what the file holds, how every element read went, integrity, structure), **Restore** (a card per site with its groups, every scope, timing, each run of a resumed restore), **Failures** (grouped by cause, with why and how to fix, and *Copy for support*), **What landed**, **Gaps**, **Readiness** (pre-flight, preview vs actual), **Validation**, **Next steps** (prioritised, plus a sign-off checklist), **Log** and **About**. Light/dark, print-ready, opens offline
- **HTML Restore Report** — Professional dark-themed report with:
  - Summary statistics cards (nodes restored, skipped, errors, elements created)
  - Connection info (source/destination URLs, timestamps, duration)
  - Per-node element breakdown with colored status badges
  - **Failed Items Table** — Every individual un-restored item with name, value, and exact error
  - Errors & warnings section
  - Collapsible full operation log
- **JSON Export** — Structured data for programmatic analysis
- **📋 Restore report** — Appears under step 3 as soon as a restore finishes, next to **📊 Full report**, **Explain errors**, **Gap report** and **CSV**
- **Agent Migration Report** — The same dark-themed, self-contained HTML (plus Excel/CSV/JSON) for the agent live run, the match plan and the status report, so both the configuration migration *and* the agent migration hand back a proper report
- **Interactive tables** — every table in every report is **searchable**, **sortable**, and deeply **filterable**: click a stat card (e.g. *Migrated*) to show only those rows, toggle colour-coded **status chips**, or pick from auto-generated **per-column dropdowns** (Site, OS, Group, …). A *Clear filters* button resets everything and the count reads *N of M*. Inline vanilla JS, no external assets, so the saved `.html` still works offline. After an export the app offers to **open the file** for you

### Operations Pages
- **Accounts & Sites** — Browse and manage console structure
- **Agents** — View and manage endpoints
- **Threats** — Monitor and respond to threats
- **Exclusions & Blocklist** — Manage allow/block lists
- **STAR Rules** — Custom detection rules management
- **Users & Roles** — RBAC management
- **Activities** — Audit log viewer
- **Deep Visibility** — Query and filter management
- **Apps & CVEs** — Application inventory and vulnerabilities
- **Threat Intel** — IOC management
- **Ranger & Rogues** — Network discovery
- **Remote Scripts** — Script library management
- **Tags** — Audit what tags a console actually holds, scope by scope, own vs inherited — plus a write probe that diagnoses why endpoint tag creation silently fails
- **Raw API** — Direct API access for any endpoint

## Installation

### macOS — one-line install (recommended)

Open Terminal and paste:

```bash
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/s1community/s1-command-center/main/installer/install.sh)"
```

That's it. The installer downloads the latest DMG, copies the app to `/Applications`, strips the macOS quarantine flag, and launches it. **No Gatekeeper prompts, no System Settings hunting** — because the script runs entirely inside Terminal (Gatekeeper only enforces on Finder double-clicks), and the quarantine flag is cleared before the app's first launch.

<details>
<summary>Optional flags</summary>

```bash
# pin a specific version
S1CC_VERSION=v3.1.0 /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/s1community/s1-command-center/main/installer/install.sh)"

# install but don't auto-launch
S1CC_NO_LAUNCH=1 /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/s1community/s1-command-center/main/installer/install.sh)"
```
</details>

### macOS — manual DMG install

1. Download the latest `S1-Command-Center-macOS.dmg` from [Releases](https://github.com/s1community/s1-command-center/releases/latest).
2. Open the DMG, drag `S1 Command Center.app` onto the `Applications` shortcut.
3. First launch: see [Troubleshooting → macOS](#macos--app-is-not-from-an-identified-developer) below.

### Windows

Download either:
- `S1-Command-Center-Windows-Setup.exe` — full installer (Start Menu + uninstaller).
- `S1-Command-Center-Windows.zip` — portable, unzip and run.

### Run from source (any platform)

#### Prerequisites
- **Python 3.10+** (tested on 3.11, 3.12, 3.13)
- **macOS**, **Windows**, or **Linux**

#### Setup

```bash
# Clone the repository
git clone https://github.com/s1community/s1-command-center.git
cd s1-command-center

# Create virtual environment
python3 -m venv venv
source venv/bin/activate  # macOS/Linux
# venv\Scripts\activate   # Windows

# Install dependencies
pip install -r requirements.txt

# Run
python main.py
```

### Dependencies
| Package | Purpose |
|---------|---------|
| `customtkinter` | Modern dark-themed GUI framework |
| `requests` | HTTP client for SentinelOne API |
| `openpyxl` | Excel report generation |
| `Pillow` | Image handling |

## Quick Start

> The sidebar's **MIGRATION** panel tracks these steps for the two connected consoles — what's done, what's running and what's next — and the strip above each migration page names the button to press.

### 1. Connect Consoles

Launch the app and go to **Connections**. Enter your SOURCE and DESTINATION console details:

| Field | Description |
|-------|-------------|
| **Name** | Friendly name (e.g. "Production US") |
| **URL** | Console URL or short name (e.g. `usea1-021` or `https://usea1-021.sentinelone.net`) |
| **API Token** | Service User API token with appropriate permissions |

Click **Save & Connect** for each console.

> **Pro Tip:** Copy a migration ticket to your clipboard and click **Paste from Ticket** to auto-fill all fields across all pages.

### 2. Backup Source

Navigate to **Backup Source**:
1. Select which levels to backup (Accounts, Sites, Groups)
2. Optionally filter by account/site/group name
3. Choose elements to include (or leave all checked)
4. Click **▶ Start Backup**
5. Save the JSON file when prompted

### 3. Restore to Destination

Navigate to **Restore to Dest** — three numbered steps, top to bottom:
1. **Backup file** — the latest backup loads automatically (or **Browse…**)
2. **What to restore** — leave the fields blank for everything, or name accounts, sites or groups (**Choose…** lists the backup's sites). The line underneath states exactly what will be restored. **⇄ Compare with destination…** shows what already exists there and what will be created, and lets you rename backup scopes to match first. Element choices are under **More options**
3. **Restore** — click **▶ Restore N nodes**, then **📊 Full report** for the whole migration in one tabbed HTML report

### 4. Move the Agents

Once the destination has the sites and groups, navigate to **Agent Migration** — one screen, three steps:
1. **What to move** — leave Accounts and Sites blank for everything, or **Choose…** them. *Into* is the destination console, or a site-token file when there is no API access to it
2. **Check** — **Check what will move** lists every source group beside the destination group it lands in. Nothing moves; **Fix names** pairs up names that differ between the consoles
3. **Migrate** — the button names how many agents it will move. Each machine is reported as it goes, and the **Agents** tab's **Failed** filter shows any that didn't make it, with the console's reason

> Agents move on their next check-in, so some will sit at *pending*. Run the **Status report** tab later to confirm they arrived.

## Backup & Restore

### Supported Elements

| Element | Backup | Restore | Notes |
|---------|:------:|:-------:|-------|
| Policy | ✅ | ✅ | Full policy configuration |
| Exclusions | ✅ | ✅ | All types: hash, path, file type, certificate, browser. Restored through the Unified Exclusions API first — it is the only one that carries the console's *Exclusion Name* |
| Blocklist | ✅ | ✅ | SHA1 and SHA256 hashes |
| Firewall Config | ✅ | ✅ | Global firewall settings |
| Firewall Rules | ✅ | ✅ | With rule ordering preserved |
| Device Control Config | ✅ | ✅ | Requires appropriate permissions |
| Device Control Rules | ✅ | ✅ | With rule ordering preserved |
| Network Quarantine | ✅ | ✅ | Config and rules |
| Tags (Firewall) | ✅ | ✅ | Firewall classification tags |
| Tags (NQ) | ✅ | ✅ | Network quarantine tags |
| Tags (Endpoint) | ✅ | ✅ | Two different objects: device inventory (Ranger) tags via `/tags`, and unified endpoint tags via the Tag Manager API — the latter needs its own token permission |
| STAR Rules | ✅ | ✅ | Custom detection rules, auto-fixes expired dates |
| Saved Filters | ✅ | ✅ | Deep Visibility saved queries |
| Threat Intel | ✅ | ✅ | IOCs (batched, up to 5000) |
| Config Overrides | ✅ | ✅ | Configuration override settings |
| Notification Settings | ✅ | ✅ | Alert notification config |
| SSO Settings | ✅ | ✅ | Single sign-on configuration |
| SMTP Settings | ✅ | ✅ | Email server settings |
| Syslog Settings | ✅ | ✅ | Syslog forwarding config |
| AD Settings | ✅ | ✅ | Active Directory integration |
| RBAC Roles | ✅ | ✅ | Role-based access control |
| Service Users | ✅ | ✅ | API service accounts |
| Log Collection Rules | ✅ | ✅ | Log collection configuration |
| Auto-upgrade Policies | ✅ | ✅ | Agent upgrade policies |
| Gateways | ⛔ | ⛔ | **No API** — `/gateways` 404s at every scope; re-configure management proxies by hand |
| Group Ranking | ✅ | ✅ | Group priority order per site |

### Error Handling

The restore process handles common issues automatically:

- **Duplicate items** → Detected and skipped (shown as "exist" in report)
- **License bundle mismatch** → Prompts to fix SKU references (e.g. Core → Complete)
- **Expired STAR rules** → Auto-extends expiration to 1 year from now
- **Expired/deleted sites** → Automatically skipped
- **Missing sites/groups** → Auto-created on destination
- **Read-only fields** → Stripped before sending to API

## Troubleshooting

### macOS — "App is not from an identified developer"

Only applies if you installed manually from the DMG. If you used the [one-line installer](#macos--one-line-install-recommended), Gatekeeper is bypassed entirely and you'll never see this prompt.

**Fastest fix** — one Terminal command:

```bash
xattr -cr "/Applications/S1 Command Center.app"
```

Then double-click the app normally. That strips the `com.apple.quarantine` flag macOS attaches to anything downloaded from the internet, which is what Gatekeeper checks against.

**GUI fix** — authorize through Settings:

1. Click the **Apple Menu ()** in the top-left corner and select **System Settings** (or System Preferences).
2. Navigate to **Privacy & Security**.
3. Scroll to the bottom — you'll see *"S1 Command Center" was blocked from use because it is not from an identified developer*.
4. Click **Open Anyway**.
5. Enter your Mac password or use Touch ID when prompted.
6. Click **Open** on the final confirmation pop-up.

> After this one-time step, the app will open normally going forward.

### Connection Errors

- **"Connection refused — invalid or expired API token"** → Verify the API token is correct and not expired. Generate a new one from the console if needed.
- **"Cannot reach console"** → Check the URL is correct (e.g. `usea1-021` or full `https://usea1-021.sentinelone.net`).

### Backup Returns 0 Nodes

- Verify the SOURCE console is connected (check the sidebar indicators)
- Check your account/site name filters — they must match exactly
- Make sure the API token has sufficient permissions (Admin role recommended)

### Restore — Site Returns 404

- A previous failed restore may have created a broken/phantom site. The app will detect this and offer to use the existing default site instead.
- If issues persist, check the destination console for duplicate or expired sites.

## Architecture

```
s1-command-center/
├── main.py           # Entry point
├── app.py            # Main window, sidebar, connections page, CLI output
├── pages.py          # Backup & Restore pages, progress table, report generator
├── pages_extra.py    # Operations pages (agents, threats, exclusions, etc.)
├── s1_api.py         # SentinelOne REST API client
├── config.py         # Configuration/context manager (saved connections)
├── export_utils.py   # HTML & Excel report generation
├── migration_report.py # Full migration report (tabbed HTML) — pure model + renderer
├── migration_guide.py  # The migration guide — steps, progress per console pair, sidebar / strip / hand-off
├── migtools.py       # Pure migration logic (preflight, reconciliation, diffs)
├── tag_audit.py      # Tag audit & endpoint-tag write probe (Tags page core)
├── theme.py          # Colour palette, fonts, widget theming
├── tests/            # pytest suite (no console required — fakes throughout)
├── requirements.txt  # Python dependencies
└── s1cc.ico          # Application icon
```

### API Client (`s1_api.py`)

The `S1API` class wraps the SentinelOne Management API v2.1 with:
- Automatic pagination for large datasets
- Retry logic with exponential backoff (skips 4xx client errors)
- Structured error handling with `S1APIError`
- Methods for all backup/restore operations

### Configuration (`config.py`)

Connections are stored in `~/.s1-command-center/contexts.json` with:
- Console name, URL, and API token
- Role assignment (source/destination)
- Automatic save on changes

API tokens are written to that file with owner-only (`0600`) permissions. OS-keychain storage is **off by default** — on macOS it otherwise prompts for the login-keychain password on every token read/write. To store tokens in the OS keychain instead (macOS Keychain / Windows Credential Manager / Secret Service), set `S1CC_ENABLE_KEYRING=1`.

## API Token Requirements

The API token needs these minimum permissions for full backup/restore:

| Permission | Required For |
|-----------|-------------|
| `Accounts.view` | Reading account structure |
| `Sites.view`, `Sites.create` | Reading/creating sites |
| `Groups.view`, `Groups.create`, `Groups.edit` | Reading/creating/reordering groups |
| `Policy.view`, `Policy.edit` | Backup/restore policies |
| `Exclusions.view`, `Exclusions.create` | Backup/restore exclusions |
| `Restrictions.view`, `Restrictions.create` | Backup/restore blocklist |
| `Firewall.view`, `Firewall.create` | Backup/restore firewall rules |
| `DeviceControl.view`, `DeviceControl.edit` | Backup/restore device control |
| `STAR.view`, `STAR.create` | Backup/restore custom rules |
| `Settings.view`, `Settings.edit` | Backup/restore settings |
| `Tags.view`, `Tags.create` | Backup/restore firewall / network-quarantine / device-inventory tags |
| `Tag Management.view`, `Tag Management.create` | Backup/restore unified endpoint tags (Tag Manager) |
| `ThreatIntelligence.view`, `ThreatIntelligence.create` | Backup/restore IOCs |

> **Endpoint tags need their own permission.** `Tags.create` does *not* cover the Tag Manager route. A token with only `Tags.create` restores firewall tags and leaves the destination's endpoint tag list empty. If tags go missing after a restore, the **Tags** page audits what the console really holds and diagnoses which half is failing.

> **Recommendation:** Use a Service User with **Admin** role for full access.

## Contributing

Contributions are welcome! Please:

1. Fork the repository
2. Create a feature branch (`git checkout -b feature/my-feature`)
3. Commit your changes (`git commit -am 'Add my feature'`)
4. Push to the branch (`git push origin feature/my-feature`)
5. Open a Pull Request

## Usage Dashboard

Live download analytics for every release, broken down by version and platform:

**[s1community.github.io/s1-command-center](https://s1community.github.io/s1-command-center/)**

Pure static page reading the public GitHub Releases API — no telemetry shipped from the app, no PII collected.

## Changelog

Full history, including the releases between v2.2.8 and v2.5.0, is in the [wiki changelog](wiki/Changelog.md).

### v3.1.0 — 2026-11-30
#### Changed
- **Migration Validation exports are marked *Operator use only. Do not share.*** — the report (HTML and JSON), the manifest and the PSO ticket comment name the differing items of every scope compared: with **Accounts** ticked, the whole parent account, not only the selected site.
- **Exports ask first** — **📄 Export Report** and **🧾 Migration Manifest** list what the file will name, with each account's item counts beyond the selected site. **No** is the default.
- **The PSO ticket comment carries counts, not names**, and is no longer copied to the clipboard; the migration guide's last step says the manifest is internal.
- **The Full report adds validation results only when you choose to** (default **No**), under a *Check before sharing* banner.
- **Accounts with a Site filter is called out** on Backup Source, Restore and Migration Validation — the Site field never dropped the parent account.
- **Save a redacted copy no longer calls the copy shareable** — only secrets are masked; names and email addresses stay.
#### Fixed
- **The 500-console-user cap is reported** — *500 of 1,234, capped* in the backup log, the validation summary and every validation export.
#### Tests
- 995 total (+33): the operator-only notices, the export confirmation, the counts-only comment, the user cap, the Accounts-with-a-Site warnings, validation opt-in in the Full report, and the redacted-copy and guide wording.

### v3.0.1 — 2026-11-24
#### Fixed
- **Restoring into a Trial account** — new sites were created with the source site's type (*Paid*), which a trial account refuses (*Cannot create a paid Site where Account is trial*), so every group under them failed with *parent site not found*. New sites now take the destination account's type.
- **A restore with failed sites or groups no longer reports success** — they now count in the completion pop-up (no more *Failures: None 🎉* with 52 of 54 scopes failed), in Explain Errors and in the restore report.
#### Tests
- 962 total (+7): the restore against a fake trial console that refuses paid sites, and refused sites and groups counted as failures.

### v3.0.0 — 2026-10-22
#### Added
- **⇄ Compare with destination** (Restore, step 2) — every account, site and group the restore touches, beside what the destination has: *✓ exists*, *+ will be created*, *≈ other case* or *✕ skipped*, with the reason, the destination scopes in that place and what already restores into each. Rename backup scopes to match before restoring (the loaded backup only — never the file or the console). An empty destination is named as such: *this restore will create everything from the backup file*.
- **Site-token file** — move agents into a destination nobody has API access to, using the partner's sheet of site names and registration tokens (CSV, TSV, Excel or pasted). When the file spells a site differently (`shira-telecom` for *Shira Telecom*), **✎ Pair sites** lets you choose its row — closest names first, also when one site is chosen.
- **The migration guide replaces the Migration Runbook page** — a checklist you had to remember to open got forgotten, so the steps now follow you: ✓ / ● / ! / … beside each MIGRATION page with an *N of 9* bar and a next-step card in the sidebar, a strip above every migration page naming the button (**Show me** lights it up), a hand-off when a step finishes, and a warning before restoring without Pre-flight or Preview or migrating agents before Validation. A step still running shows *RUNNING*, never done. Kept per SOURCE → DESTINATION pair across restarts.
- **Choose… for Account, Site and Group** — on Backup Source the names come from the console (a searchable checkbox list; sites follow the Account field, groups the Site field, and a name like *Default site* that every account repeats is one row); on Restore, Account and Group join Site, listed from the loaded backup.
#### Changed
- **The MIGRATION section is in the order the work happens** — Connections, Backup Source, Restore to Dest, Migration Validation, Agent Migration. Pre-flight now comes after the backup it reads (the old runbook listed it first).
- **A new Agent Migration screen** — three steps (What to move → Check → Migrate), one filled button at a time; checking reads only the destination accounts it needs, and a plan can't run stale or twice.
- **Fix names compares both consoles side by side** — an account › site › group tree with reasons, destination candidates and what already pairs with each, filters and search; fixes stick across destination reads.
- **The restore's account-name warning opens Compare with destination**, and the restore confirmation says when the destination has no accounts yet.
- **Lists that don't freeze** — the migration lists draw 5,000 rows on the same 60 widgets as 50.
- **Account / Site / Group take several names** on Backup Source (and ⭐ STAR → Excel) and on Restore. On Backup Source a name that exists anywhere at its level now matches exactly everywhere — *Servers* no longer also takes another site's *Linux Servers* — and each scope is listed once.
- **A new app icon** — a modern radar with CC on its hub: vivid violet, a glass bezel, a glowing sweep and a pinging detection, drawn for every size so it still reads at 16 px, with each platform's own layout (the macOS Dock grid, a full Windows tile).
#### Fixed
- **Fix names no longer freezes the app** when you select a scope or resize the window — the text beside the tree used to re-wrap back and forth forever.
#### Tests
- 955 total (+238): the Fix names freeze; the restore comparison, renames and window; the Restore screen and confirmation; site-token files and pairing a site the file spells differently; the Agent Migration page end-to-end against fake consoles; the migration guide — step order, progress per console pair, steps still running, hand-offs, the two warnings and the page flags it reads; the Choose… lists on Backup Source and Restore and the several-name Account / Site / Group fields; the app icons.

### v2.8.0 — 2026-10-08
#### Added
- **📊 Full migration report** — after a restore, one interactive HTML file with the whole migration in eleven tabs: overview, backup, restore (site by site), failures with the fix, what landed, gaps, readiness, validation, next steps, log and about. Searchable, filterable tables; light/dark; print-ready; self-contained. A stopped-and-resumed restore is reported as one migration.
- **Backups record how they went** — timing, operator, tool version, planned vs saved scopes, failed scopes and every element read's result, shown in the report's Backup tab (older files still load).
#### Tests
- 717 total (+25): the report model and HTML, and the Restore screen building and saving it. Checked end-to-end in headless Chrome.

### v2.7.0 — 2026-10-07
#### Changed
- **A new Restore screen** — three numbered steps (Backup file → What to restore → Restore) instead of three rows of buttons. One filled button at a time, controls that appear only when they apply, a live "what will be restored" line, the Restore button names the node count, **⚡ Unattended** is a switch on the one Restore button (it still confirms once), advanced options are folded under **More options**, and Progress / Backup vs destination are tabs.
- **Progress, site by site** — a card per site (plus the account and global settings) with its own done/total count and bar; groups are numbered 1, 2, 3 within their site and the status line says *site 3 of 4 · FAO-ROME — group 2 of 3*. Cards fold and unfold, **Show failed only** hides what went through, and nodes a Resume passes over show as done. Backup uses the same view.
- **Big restores stay responsive** — the progress list is drawn rather than built from widgets: 600+ nodes appear in a fraction of a second instead of tens of seconds.
#### Fixed
- **Restoring one site restored others too** — a named site (or several, comma-separated or ticked with **Choose…**) now restores only those sites and their groups, plus their own account when Accounts is ticked; Auto Restore and Resume no longer ignore the fields.
- **Loading a restore report as a backup** failed with "'str' object has no attribute 'get'" — it is now named for what it is, and auto-load skips non-backup files.
#### Tests
- 692 total (+90): the new Restore screen, restoring only the named sites, and the site-by-site progress (numbering, counts, folding, failed-only filter, status line, resumed nodes).

### v2.6.2 — 2026-09-23
#### Added
- **Much richer report filtering** — building on v2.6.1's search + sort: **clickable stat cards** (click *Migrated* to show only migrated agents), **colour-coded status chips** (multi-select, with counts), **per-column dropdown filters** (Site, OS, Group, …) and a **Clear filters** button. Everything combines and the count reads *N of M*. Applies to every report.
#### Tests
- 602 total (+2). Card-click ("only Migrated" → 5 of 13) and a column dropdown (Site=Branch → 4 of 13) verified in headless Chrome.

### v2.6.1 — 2026-09-23
#### Added
- **Interactive reports** — every table in every report (agent live run / status / match plan, plus the configuration **Restore Report** and the **Migration Validation Report**) now has a **filter box** and **click-to-sort** columns. Ships as inline vanilla JavaScript with no external assets, so the saved `.html` still opens offline and unchanged; untrusted values stay HTML-escaped.
- **Open after export** — after saving a report the app asks *"Open it now?"* and opens it with the OS default handler (`open` / `os.startfile` / `xdg-open`).
#### Tests
- 600 total (+4): interactive markup, the shared script's auto-bootstrap of plain `.data-table` tables, and the open-after-export prompt. Filter/sort verified end-to-end in headless Chrome.

### v2.6.0 — 2026-09-23
#### Added
- **Full HTML reports for agent migration** — the live run, the match plan and the status report now export the same polished, self-contained HTML as the restore report: stat cards, source/destination info, colour-coded status badges, a *did-not-migrate* section with the console's own reason per machine, and the complete agent list. Excel, flat CSV and JSON come from the same **Export** button. The settings/configuration migration already had its HTML Restore Report; both sides now match.
- **The passphrase option spells out its cost** — the status report's **Include passphrases** switch now warns, and asks for confirmation before running, that fetching passphrases is one API call per agent (slow on a large scope), that **SentinelOne records every fetch in the source console's activity log**, and that the exported report contains secrets. A report that carries passphrases prints a red banner saying the same.
#### Tests
- 596 total (+12): the report builders, HTML escaping and badges, the passphrase activity-log warning, and the export format list.

### v2.5.0 — 2026-09-21
#### Added
- **Agent Migration** — moves the agents themselves, so each source group's endpoints land in the same-named destination group using that group's own registration token. Guided three steps: read the destination, match the scopes (nothing is sent — this step physically cannot move an agent), migrate. Every machine is named as it goes.
- **Per-agent confirmation** — `move-to-console` replies with a count and nothing else, so each agent is read back afterwards and reported as *moved*, *pending* or *failed* on its own. A rejected batch marks every agent in it failed with the console's own error text.
- **Scope choosers** — **Choose…** on every account and site field opens a searchable, tickable list. The search runs on the console one bounded page at a time, so a tenant with thousands of sites opens as fast as one with five.
- **Missing destination accounts are created during restore** — `POST /accounts` requires every licence bundle to carry `surfaces` and rejects the read-only extras `GET /accounts` returns, so the licences block is rebuilt field by field. The account is read back rather than assumed created, and a name held by an expired or deleted account is surfaced as the cause.
- **Pre-flight checks whether the console will create accounts at all** — account creation needs Global permissions *and* an MSSP deployment; a non-MSSP console refuses it whatever the token. Pre-flight says so up front, and **Diagnose account creation** reports who the token is and what the console answers.

#### Bug Fixes
- **A large restore looked frozen** — the before/after diff read every element of every node twice (~15,000 calls on a big migration) to fill a panel needing only the node's identity; those snapshots are now identity-only. The node dropdown, which built one Tk menu entry per node, is capped.
- **A failing account no longer buries its own cause** — it stopped hundreds of child failures from hiding the console's actual words.
- **An RBAC role that grants nothing is no longer posted** — S1 refuses it outright, so the run reports what really went wrong instead of retrying into a guaranteed failure.
- **Roles now report when there were none** (DJ Wilhelm) — silence looked identical to RBAC being skipped.

#### Changed
- Scope listings are cached for the duration of a restore (opt-in, invalidated whenever a scope is created), so resolving hundreds of nodes stops re-fetching the same lists.
- 584 tests, up from 440.

### v2.2.8 — 2026-09-02
#### Bug Fixes
- **Four elements were never backed up, and nothing said so** — auto-upgrade policies, log collection rules, webhooks and scheduled reports were requested against API paths that don't exist. Each call 404'd, the backup recorded that as *"n/a"*, and the elements were simply absent from the file. Selecting all 33 elements made no difference; there was nothing wrong with the operator's choices. Real paths are now used: `/upgrade-policy/policies`, `/log-collection/rules` and `/report-tasks`.
- **A missing route no longer hides behind "n/a"** — a `403` is the console declining and is still reported as *n/a*, but a `404` means the tool asked for a path that doesn't exist. That's a defect in the tool and is now reported as an error, loudly. Collapsing the two is what let four elements go missing for an entire migration.
- **Auto-upgrade policies needed a different kind of request entirely** — this resource is scoped by `scopeLevel`/`scopeId` rather than the usual filter, pages with `skip`/`limit` rather than a cursor, and requires `osType`, so a single call can only ever see one OS family. All three are now queried, at every scope level including groups.
- **Webhooks can't be migrated at all** — there is no webhook endpoint anywhere in the v2.1 API. Rather than calling an invented route and reporting the failure as *n/a*, the tool now states plainly that webhooks must be recreated by hand, and the migration-scope deck lists them as manual.

#### Changed
- Auto-upgrade policies are captured at group scope as well as account and site.
- Guard tests pin all four routes, assert `POST /upgrade-policy/policy` is never confused with `POST /upgrade-policy/policies` (which deactivates every policy in the scope), and fail CI if a `404` is ever folded back into *n/a*.

### v2.2.7 — 2026-09-01
#### Bug Fixes
- **Config overrides were recreated at the wrong scope, several times over** — `GET /config-override` returns every *descendant* scope's overrides as well as the node's own, so an account query also hands back the overrides belonging to its sites and groups. Nothing filtered that, and the restore then stamped the node's own type onto each one — so a group's override was created at the account, and again at the site, and again at the group. On one real tenant that turned 17 overrides into 47 create calls, 17 of them at a scope they never belonged to. Each override now keeps its own scope and is restored only on the node that owns it.
- **Overrides carried the source console's IDs** — an override echoes its `account`, `site` and `group` back as nested objects. The field filter only removed the flat `accountId` / `siteId` / `groupId` forms, so source-tenant IDs travelled into the destination payload. They're stripped now.
- **An element with nothing to restore left no trace** — when a backup held no data for a selected element, the restore skipped it with no row and no error, so the report looked clean while the destination was missing configuration. This is what made absent auto-upgrade policies, log-collection rules, webhooks and scheduled reports read as a failed migration rather than a backup that never captured them. Every selected element now reports, and *"0"* (nothing to restore) is distinguished from *"0 (not in backup)"* (never captured).
- **An override with no home is now visible** — one whose own scope isn't part of the migration has nowhere to be restored to. It used to be silently misfiled at the parent; the run now says how many were skipped and why.

#### Changed
- Backups store only the overrides each scope actually owns, so the same override is no longer duplicated at every level above it. Existing backups are repaired on restore — no need to re-capture.

### v2.2.6 — 2026-08-23
#### Bug Fixes
- **Endpoint tags failed to restore — all of them, everywhere** — *"Validation Error :: data: type, key, value: Missing data for required field (code 4000010)"* on every unified endpoint tag at every scope. The type was a guess: `POST /tag-manager` validates it, and every tag `GET /agents/tags` returns is typed **`agents`**, not `endpoints`. Worse, that isn't what the error said — after a rejection the client re-sent the tag in two other envelopes and reported the *last* error, so the console's answer about the real request was buried under its answer to a guess. One request is sent now, and its error is the one you see.
- **A tag with no value was rejected too** — `value` is required, and the console stores `""` for a key-only tag; the field is now always sent.
- **Endpoint tags stopped duplicating down the tree** — they record their level in `scopeLevel`, not the `scope` field named tags use, so an account's tags were recreated under every site below it. They're now filtered to the scope that owns them, like every other tag type.
- **STAR rule import always aimed at the tenant** ([#7](https://github.com/s1community/s1-command-center/issues/7)) — *"User …:account can not create rule with higher scope None:tenant"*: the page had no way to choose a scope, so a token scoped to an account or site was asking to create rules above itself and every rule was refused. **Account** and **Site** boxes now scope both Load and Import, the same way they do on Exclusions & Blocklist.
- **A scope-limited token is no longer a dead end** — when the tenant is refused and the token can reach exactly one account, the import moves there and says where the rules landed; with several accounts reachable it reports the error and how to fix it rather than guessing.

#### Changed
- `resolve_scope_filter` / `scope_label` are shared by the operations pages, and the STAR import loop moved into `pages_extra.import_star_rules` so it can be tested outside the UI.

### v2.2.5 — 2026-08-21
#### Bug Fixes
- **Report export crashed on Windows** ([#3](https://github.com/s1community/s1-command-center/issues/3)) — `'charmap' codec can't encode characters…`: files were written in the platform default encoding (cp1252 on Windows), so one accent or dash in a rule name broke the export. Every file the app reads and writes is now explicitly UTF-8. Exports that didn't crash were writing cp1252 bytes into HTML declaring `charset="utf-8"`, which rendered as mojibake.
- **STAR rule import created nothing and reported success** ([#4](https://github.com/s1community/s1-command-center/issues/4)) — the page posted exported rules back unchanged, which the create endpoint rejects for read-only fields, null values and an out-of-range expiry. Rules are now prepared the same way a migration restore prepares them.
- **Import errors were silently discarded** — the console's explanation is now logged per rule and shown in an error dialog, instead of `✓ Imported 0/1` at success level.

#### Changed
- The restore path and the Operations import share one STAR payload builder (`migtools.prepare_star_rule`), so the ops page can't miss fixes the restore path already has.

### v2.2.4 — 2026-08-21
#### Bug Fixes
- **The tag diagnosis stated a cause it hadn't proven** — "no format worked" was reported as a missing `Tag Management.create` permission. A global-admin token with that permission granted produced the same verdict, because asking a single listing route and discarding the console's reply can't tell "discarded the write" from "stored it somewhere else". Both are now reported, each with its own next step.
- **Endpoint tags were only looked for on `GET /agents/tags`** — a console serving them elsewhere was reported as having none. Every known route is tried, and the answering route is named.
- **Read-back matched the `key` field exactly** — `tagName` and `name` now count, case-insensitively.

#### New
- **The console's raw response is recorded per request format** and logged, so a create the console claims but nothing can list is its own verdict rather than a silent no-op.
- **The diagnosis can be saved as a report** — formats, outcomes, routes and raw responses, for sending on.

### v2.2.3 — 2026-08-19
#### Bug Fixes
- **Result tables drew their first row over the column headers** — a batched load numbered the first row one place too high, so it shared a grid row with the header. Affected every operations page; most visible on the Tags audit, where "own" appeared printed over "owned".

### v2.2.2 — 2026-08-16
#### New
- **Tag audit, built into the app** — the v2.2.1 audit was a command-line script, which meant cloning the repo to answer "did my tags actually land?". It's now the **Tags** page (Operations → Inventory). **Run Audit** is read-only and lists every tag the chosen console really holds, per scope, from both tag APIs, separating each scope's own tags from inherited ones — filterable by tag type, account and site, and exportable. **Diagnose endpoint tags** writes (with confirmation): it tries each request format `POST /tag-manager` may accept using throwaway `s1cc-probe-…` keys, re-reads to see which one actually stored, deletes them again, and reports either the format that works or that the console accepts and discards everything — what a token without `Tag Management.create` looks like.
- **An empty endpoint tag list explains itself** — if the audit finds none, the summary says so and points at the diagnosis rather than leaving a blank table.

#### Changed
- Restore errors for failed tag creates now point at the Tags page instead of a script.

### v2.2.1 — 2026-08-16
#### Bug Fixes
- **A tag create the console throws away is no longer reported as success** — `POST /tag-manager` answers `200` to a body it doesn't store, so a restore could report ~150 endpoint tags created against a destination whose Tag Manager list stayed empty. Creation now has to see a created object in the response (an id, a non-empty list, or a positive `affected` count) before it counts as new; anything else is an error on the node, not a phantom "N new". The request is also retried in each envelope the route accepts — but only after reading the tag back and confirming it isn't there, so a console that stores the tag and answers with an empty body can't end up with duplicates.
- **Failed endpoint tags are named properly** — key/value tags have no `name`, so the failure list showed only the value ("Finance"). It now reads `key=value`.

#### New
- **Tag audit tooling** — lists every tag a console actually holds, per scope, separating a scope's own tags from inherited ones, so you can confirm a restore landed without re-running it. An opt-in write probe finds which `POST /tag-manager` body the console really stores and cleans up after itself. Shipped here as a script; moved into the Tags page in v2.2.2.

#### Docs
- **Endpoint tags need `Tag Management.create`** — a separate permission from `Tags.create`, now listed in the API token permissions page.

### v2.2.0 — 2026-08-13
#### Bug Fixes
- **Endpoint tags are finally restored** — selecting **tags_endpoint** backed the tags up, counted them in preview/validation and listed them in the restore report, but the restore loop had no branch for them at all: nothing was created on the destination and no error was raised, so a "restore tags" run looked successful while the destination stayed empty. Device-inventory tags now restore through `/tags` and unified endpoint tags through the Tag Manager API.
- **Endpoint tag backup hit a route that doesn't exist** — unified endpoint tags were read from `/endpoint-tags`, which isn't a SentinelOne API endpoint. The 404 was swallowed as "n/a", so those tags were never in the backup file in the first place. Listing now uses `/agents/tags` and creation `POST /tag-manager`.
- **Firewall / network-quarantine tag creation no longer sends read-only fields** — the create payload carried `kind`, which the console rejects, and omitted the tag scope. Payloads are now rebuilt from the writable fields only, with the destination scope stamped in (and a retry without it for consoles that don't accept it).
- **Inherited tags no longer duplicate down the tree** — `GET /tags` returns the tags a scope inherits from its parents, so restoring a site re-created the account and global tags at site level. Tags are now filtered to the scope that actually owns them, matching the existing firewall / device-control / STAR behaviour.
- **A tag step that does nothing now says so** — every selected tag group reports a row (`0` included) instead of silently disappearing from the restore report.

#### Tests
- New restore-coverage guard: every element the backup captures must have a restore branch (or a documented exception), so "backed up but never restored" can't ship again. Plus coverage for tag scope filtering, tag/endpoint-tag payload building, and the corrected API routes. 180 tests total.

### v2.1.10 — 2026-07-29
#### Bug Fixes
- **Saved filters now actually restore — and dynamic groups stay dynamic** — a migrated site could come out with none of its Deep Visibility filters, every dynamic group downgraded to **static**, and an empty **Group Ranking** page. All three were the same bug: `/filters` reports a filter's own scope as `scopeLevel`, and that source value was still being sent in the create payload even though the destination scope travels separately in the request's `filter` envelope. The console rejected every create, so no filters landed; group restore then couldn't resolve each dynamic group's filter by name and created it static, and S1 only ranks dynamic groups, so ranking came up empty. `scopeLevel` is now stripped alongside the other scope references. Re-running a restore repairs an affected site.

#### New
- **Export STAR rules to Excel** — a **⭐ STAR → Excel** button on the Backup page reads every custom detection rule live from the selected console (no backup required) and writes a two-sheet workbook: a *Summary* with totals and breakdowns by scope / status / severity / account, and a *STAR Rules* sheet with all 24 fields per rule, frozen header, auto-filter on, and colour-coded scope / status / severity. Honours the page's Account Name / Site Name filters.
- **Targeted STAR rule cleanup** — the cleanup script gained `--site-name` / `--site-id` and `--mode all-site-scoped`, to strip every site-scoped rule from a site that a pre-2.1.9 build filled with copies of the tenant's global ruleset.

### v2.1.9 — 2026-07-28
#### Bug Fixes
- **Custom detection (STAR) rules no longer duplicate across scopes** — an account-scoped rule was captured at the account *and* under every child site, then re-created at each one, so a single rule ended up repeated per site on the destination. The `/cloud-detection/rules` API returns inherited rules at every scope level; backup and restore now filter each rule to its own scope, matching the existing firewall / device-control behaviour. The restore-side filter also repairs backups taken with earlier builds, so no re-capture is needed.

#### New
- **Duplicate STAR rule cleanup script** — `scripts/cleanup_duplicate_star_rules.py` finds site-scoped rules that duplicate an account/global rule and bulk-deletes them through the Delete Rules API (the console UI can't filter or bulk-select by site scope). Dry-run by default; `--delete` to apply.

### v2.1.8 — 2026-07-28
#### Bug Fixes
- **Backup name filters now prefer an exact match** — typing a specific **Site Name** like `Servers` no longer also backs up supersets such as `HighQ_Servers` or `TR-Servers`. When a name matches exactly it wins; if nothing matches exactly, partial (substring) matching still works as a fallback. The same exact-preferred rule applies to the **Account Name** and **Group Name** filters and the migration/preview tree.

### v2.1.7 — 2026-07-27
#### Bug Fixes
- **Custom RBAC roles now restore correctly** — role creation was rejected with "Unknown field" / "Missing required field" validation errors. Restore now sends the role scope as the required top-level `filter`, drops the read-only fields the API rejects (`scope`, `predefinedRole`, `accountIds`, `pages`), and rebuilds each role from the destination console's own role template so permissions carry over even across consoles with different licensed features.
- **Backup account matching is more reliable** — Account Name filters now normalize invisible Unicode/control characters, copied rich-text spacing, and case before matching API account names. If a stale ticket account ID is present, backup falls back to the visible Account Name instead of returning 0 nodes.

### v2.1.6 — 2026-07-22
#### Bug Fixes
- **API calls no longer fail with opaque decompression errors** — requests now prefer uncompressed JSON responses, and any bad compressed response is wrapped with the API endpoint and a clear decode-failure message.

### v2.1.5 — 2026-07-22
#### Improvements
- **Account-scoped RBAC roles are now backed up and restored** — role backup now queries the selected account scope and captures full role definitions; restore re-creates custom account roles before creating console users so role assignments can map by name.
- **Restore element info icons work again** — the ⓘ buttons now open hover/click tooltips instead of silently writing help text to the output console.
- **Restore log export defaults to JSON** — JSON is now the default export format, and the HTML report expands the full operation log by default when selected.
- **Source vs destination validation now compares every item** — large exclusion sets are no longer sampled at 50 entries, so missing path exclusions deep in a 300-item list are surfaced in the validation export.
- **Operations → Exclusions & Blocklist is scope-aware** — add Account/Site filters to load account/site-scoped exclusions instead of only tenant-scoped entries.

### v2.1.4 — 2026-07-14
#### Improvements
- **Restore progress bar redesigned** — the bar, timer, and live status no longer float to the right of the RUN buttons with a big gap; they now sit in a dedicated full-width strip directly under the buttons (bar spans the page, timer + status right-aligned).

### v2.1.3 — 2026-07-14
#### Improvements
- **macOS Keychain toggle now warns before it bites** — Enabling "Store API tokens in OS keychain" on an unsigned build makes macOS prompt for keychain permission on every launch and after every update. The toggle now confirms this before enabling and reverts if you decline. Default stays OFF (owner-only `0600` file, no prompts). Getting the prompt after an upgrade? Turn this toggle OFF in Settings → Security & Storage.

### v2.1.2 — 2026-07-14
#### Bug Fixes
- **Restore no longer looks like it's stuck "Snapshotting" while it's actually restoring** — the pre-restore snapshot label (`📸 Snapshot …`) lingered on the status line for the whole restore. It's now cleared when the snapshot finishes, and the restore shows a live `Restoring i/total: <node>…` label so the current phase is always clear.

### v2.1.1 — 2026-07-14
Restore reliability release.
#### Bug Fixes
- **Policy restore no longer fails on forensics auto-triggering** — Restoring a policy whose `forensicsAutoTriggering` references a RemoteOps forensic-script profile that doesn't exist on the destination failed the whole policy with *"Bad auto-triggering policy information provided (code 4000010)"*. Restore now drops just that block and retries so the rest of the policy lands. Verified live.
- **STAR custom-detection rules no longer rejected on restore** — Creating a STAR rule failed with *"data: activeResponse: Unknown field (code 4000010)"*; the read-only `activeResponse` field is now stripped before create. Verified live.
#### Improvements
- **"Snapshot first" is now interruptible and shows progress** — the pre-restore destination snapshot shows per-node progress (`i/total: path`) and honors **Skip**/**Stop** mid-snapshot instead of looking frozen (captured data is still saved for rollback).
- **Per-element Skip button** — the Skip button names the element/phase currently running (e.g. "⏭ Skip FW rules") and every restore step honors it and re-enables between elements, so each element is independently skippable.

### v2.1.0 — 2026-07-13
UI/UX release.
#### New
- **Settings page** — a **⚙ Settings** button in the sidebar footer opens a preferences page: **theme (Light / Dark / System)**, UI scale, start-in-fullscreen, open OUTPUT console on launch, default "Snapshot first" for restores, OS-keychain token storage, and default "Ignore SSL errors" for new connections. Preferences auto-save (plus a **Save Settings** button) to `~/.s1-command-center/settings.json` and **persist across restarts and app updates**.
- **Light / Dark mode** — a full light theme with a live Light / Dark / System switch.
#### Improvements
- **Restore page re-organized by workflow** — the action bar is grouped into three labeled phases: **1 · Prepare** (Pre-flight, Preview vs Dest, Set Defaults, Snapshot first), **2 · Run** (Restore, Auto Restore, Resume, Stop, Skip Element), and **3 · Review** (Export Log, Explain Errors, Redacted Copy, Rollback).
- **Restore account-name guard** — if none of the backup's account names exist on the destination console, the app warns before restoring and offers to jump to Structure Operations → Mangle Rename, so you don't accidentally create a brand-new account.
- **Picture logo** — the sidebar shows the app's radar logo instead of the text "S1" tile (falls back to the tile if unavailable).
- **Fullscreen** — toggle with ⌘⇧F (or F11); press Esc to exit.
- **Help tooltips** — the "?" buttons now show a hover/click tooltip instead of writing help into the OUTPUT console.
#### Bug Fixes
- **App no longer closes itself on macOS** — a help tooltip used a `-topmost` borderless window that could tear down the whole app a few seconds after launch. Fixed (plus a regression check).

### v2.0.3 — 2026-07-13
#### Bug Fixes
- **App no longer crashes on startup** — v2.0.1 and v2.0.2 crashed immediately on launch with `NameError: name 'APP_VERSION' is not defined`: the sidebar footer referenced the app version without `app.py` importing it. Fixed the import and added a regression test so it can't recur.

### v2.0.2 — 2026-07-13
#### Improvements
- **No more macOS keychain prompts** — OS-keychain token storage is now opt-in (`S1CC_ENABLE_KEYRING=1`) instead of on by default, so macOS no longer shows the "S1 Command Center wants to use your confidential information…" login-keychain prompt on every token read/write. Tokens are kept in the owner-only (`0600`) `contexts.json` unless you opt back in.

### v2.0.1 — 2026-07-13
#### Improvements
- **Reset All is a true clean slate** — 🔄 Reset All now permanently deletes every saved connection (source & destination, plus their OS-keyring tokens) in addition to clearing all page fields, so nothing carries over into the next migration.
- **Jira-ready completion report** — The Migration Complete popup's "📋 Copy All" text now leads with a `cc: @migration-team` mention placeholder and a `Migration was completed with S1 Command Center vX.Y.Z for the <scope>` summary line, ready to paste into the ticket.

### v2.0.0 — 2026-07-08
Major version milestone — rolls up the v1.7–v1.8 migration-workflow & verification work into a stable **2.0**, plus the firewall-rule migration fixes below.
#### Bug Fixes
- **Multi-IP firewall rules transfer completely** — Rules with more than one remote host (IP, CIDR, or FQDN) were restored with only the first entry. SentinelOne stores multiple hosts in the plural `remoteHosts`/`localHosts` arrays, but the restore whitelist kept only the legacy singular `remoteHost`/`localHost`. Fixed — all hosts now migrate. (Multiple *ports* were never affected.)
- **Inherited firewall rules no longer leak into child-scope restores** — A site/group restore no longer re-creates the account/global rules that the API returns as inherited; firewall rules are filtered to the node's own scope (matching Device Control). Fixes account-scoped rules still being restored after unchecking the **Account** restore level.

### v1.8.0 — 2026-06-30
#### Migration workflow
- **Migration Runbook** — Guided, ordered checklist for the whole job: connect → pre-flight → backup → preview → restore → validate → manifest.
- **Pre-flight readiness check** — Validates destination reachability, token validity/scope, and target existence *before* you commit (read-only pass/warn/fail).
- **Agent-migration reconciliation** — ✓ Verify Move reconciles source/destination counts and lists stragglers after an agent move.
#### Verification
- **Field-level settings/policy diff** — Policy, the three module configs, and SSO/SMTP/syslog/AD now get a value-level field diff, not just present/absent.
#### Operations
- **Operation audit history** — Every backup/restore/validate/agent-migrate is appended to `~/.s1-command-center/audit.jsonl`; a 📜 History button shows recent operations.
- **Scheduled backups** — ⏰ interval selector (Hourly/6h/12h/Daily) runs the current backup automatically while the app is open.

### v1.7.0 — 2026-06-29
#### Reliability / scale
- **Rate-limit visibility** — The API client tracks HTTP 429 throttling and says so in the log when a job slows down, instead of appearing frozen.
#### Security
- **API tokens can live in the OS keyring** — When `keyring` and a working OS backend (macOS Keychain / Windows Credential Manager / Secret Service) are present, tokens are stored there and `contexts.json` holds only a sentinel. Degrades gracefully to file storage.
- **Redacted backup export** — 🛡 Redacted Copy produces a sanitised backup JSON (SMTP/AD/SSO/syslog passwords, tokens, and keys masked) that's safe to attach to a ticket.
#### Build
- **Keyring bundled** — Build scripts and the PyInstaller spec now collect `keyring` + the platform backend so OS-keyring storage works in packaged apps.

### v1.6.0 — 2026-06-29
#### UI Redesign
- **New design system** — A complete visual overhaul built around the SentinelOne brand violet (`#7C3AED`) on a refined slate-charcoal dark theme, centralised in a new `theme.py` so the whole app themes from one place. Buttons, inputs, checkboxes, sliders, progress bars, scrollbars, and dropdowns all adopt the palette automatically.
- **Cross-platform fonts** — The UI now renders in the native system font per OS (SF Pro Text / Menlo on macOS, Segoe UI / Consolas on Windows, DejaVu on Linux) instead of Windows-only fonts that fell back to an unstyled default on macOS/Linux.
- **Redesigned sidebar** — Brand lockup with a violet logo mark, a connection-status card with live SRC/DST dots, section eyebrows, and a violet active-indicator bar on the selected page. The MIGRATION workflow sits in its own distinct violet-tinted panel, set apart from OPERATIONS.
- **OUTPUT console as a drawer** — The log is now a collapsible drawer that slides up from an always-visible status line (which mirrors the latest log entry, colour-coded). It's resizable via a drag handle and has an explicit Collapse control. Clicking any **?** help button opens it automatically.
- **Adaptive scaling** — The window opens proportional to your screen, and the whole UI auto-scales as the window grows so it never looks cramped on large/full-screen displays. Manual zoom via ⌘/Ctrl +/-/0.

#### Safety
- **Critical-operation lock** — While a backup or restore is running, every control except Stop / Skip Element (and the log drawer) is disabled, so nothing can disturb the running job or navigate away mid-operation.

#### Security & Quality
- **Credential files hardened** — Saved API tokens (`contexts.json`), Atlas cookies, and backup JSON files are now written with owner-only (`0600`) permissions, and the config directory is `0700`.
- **Reproducible builds** — Added `requirements-lock.txt` (fully pinned) and corrected an unsatisfiable `requests` version floor.
- **Test suite** — Added a pytest suite (API client retry/error handling + pure restore helpers) and `requirements-dev.txt`.
- **Backup error visibility** — Replaced silent `except: pass` blocks in the backup path with logged warnings, so a "0 nodes" or partial backup now explains itself in the OUTPUT log instead of failing silently.
- **Restore refactor** — Hoisted pure restore helpers to module level (now unit-tested) and de-duplicated the per-element summary logging.

### v1.5.0 — 2026-06-22
#### New Features
- **⚡ Auto Restore** — New button that runs a fully automatic migration with zero prompts. Automatically creates all missing accounts, sites, and groups on the destination. No confirmation dialogs, no filters — click and walk away.
- **↻ Resume** — New button to resume a previously stopped or failed restore from exactly where it left off. Already-completed nodes are skipped; cancelled and errored nodes are retried automatically.
- **Auto-create accounts** — When an account doesn't exist on the destination, a custom dialog offers three choices: **Create** (this account), **Create All** (all remaining), or **Skip**. Replaces the old system Yes/No/Cancel dialog with clear labels.
- **Auto-create sites & groups** — Sites and groups under auto-created accounts are created automatically during migration.
- **Filter bypass for global restores** — When the Global checkbox is checked (or Auto Restore / Create All is used), account/site/group name filters are automatically bypassed.

#### UI
- **Reorganized button layout** — Two clear rows with color-coded groups: Launch (green — Restore, Auto Restore, Resume), Control (red/orange — Stop, Skip Element), Results (blue — Export Log, Explain Errors), Setup (gray — Set Defaults).

#### Improvements
- **Smarter license handling** — Account creation strips add-on bundles (Purple AI, Ranger, etc.) and retries with fallbacks.
- **Auto-mode for site conflicts** — In Auto Restore mode, default-site conflicts and missing sites are resolved without prompts.
- **SKU fix auto-accept** — In Auto Restore mode, SKU/bundle mismatch fixes are applied automatically.

### v1.4.0 — 2026-06-03
#### New Features
- **Migration Validation page** — New MIGRATION tab that compares the **live source** console against the **live destination** and explains every difference in plain English. Matches accounts/sites/groups by name (rename-aware), then diffs every config element (policy, exclusions, blocklist, firewall rules/locations, device control, network quarantine, saved filters, config overrides) by count **and** by item name. The GUI shows a compact per-node summary with the exact missing/extra item names; the **Export Report** (HTML) lists every differing item by name with a "why" and "what to do" for each. Source/Destination URLs and scope entries are shown inline and auto-filled by **Paste from Clipboard** (ticket).

#### Dependencies
- Bumped `requests` (>= 2.34.2) and `Pillow` (>= 12.2.0). `customtkinter` (>= 5.2.2) and `openpyxl` (>= 3.1.5) unchanged (already latest).

### v1.3.8 — 2026-05-29
#### Analytics
- **Usage dashboard** — New static dashboard at [`docs/index.html`](docs/index.html) (live at [s1community.github.io/s1-command-center](https://s1community.github.io/s1-command-center/) once GitHub Pages is enabled). Reads the public GitHub Releases API and renders total downloads, macOS-vs-Windows split, per-version stacked-bar chart, platform doughnut, and a per-asset breakdown table. Auto-refreshes every 5 minutes. Zero client-side telemetry — no event collection from the app itself, just public release-download counts that GitHub already publishes.

### v1.3.7 — 2026-05-29
#### Documentation (macOS)
- **DMG `README.txt` and GitHub release notes now lead with the one-liner installer**, instead of "double-click the DMG to install" which sent users straight into the Gatekeeper trap. The drag-to-Applications flow stays as the fallback below.

### v1.3.6 — 2026-05-29
#### Packaging (macOS)
- **One-line installer** — New recommended install path: `/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/s1community/s1-command-center/main/installer/install.sh)"`. Downloads the latest DMG, copies to `/Applications`, strips `com.apple.quarantine`, launches. **Zero Gatekeeper prompts** because Terminal-invoked scripts bypass Gatekeeper, and the quarantine flag is cleared before any `open` call. Supports `S1CC_VERSION=vX.Y.Z` (pin) and `S1CC_NO_LAUNCH=1` (don't auto-launch).

### v1.3.5 — 2026-05-29
#### Packaging (macOS)
- **Dropped the `Install & Launch.command`** — macOS Sequoia (15.x) removed the right-click → Open Gatekeeper bypass for unsigned shell scripts, so the launcher script was itself getting blocked. DMG now uses the standard drag-to-Applications layout (app + `Applications` symlink) and the README explains the one-time *System Settings → Privacy & Security → Open Anyway* unblock flow.

### v1.3.4 — 2026-05-29
#### UI
- **New app icon** — Replaced the legacy icon with a command-center radar scope in SentinelOne brand purple (`#7C3AED`). Generated by `scripts/build_icon.py` at native resolutions for both platforms: Windows `.ico` (16…256) and macOS `.icns` (16…1024 incl. @2x). macOS builds now consume the native `.icns` directly.

### v1.3.3 — 2026-05-28
#### Packaging
- **Windows full installer** — Releases now ship `S1-Command-Center-Windows-Setup.exe` (built with Inno Setup 6) alongside the portable ZIP. Installs to `Program Files\S1 Command Center`, creates Start Menu + optional desktop shortcuts, and registers a proper uninstaller in *Add or Remove Programs*.

### v1.3.2 — 2026-05-28
#### Bug Fixes
- **Windows EDR false-positive on export** — Auto-opening exported reports via `os.startfile()` (Windows) / `subprocess.Popen(["open"|"xdg-open", ...])` (macOS/Linux) was tripping behavioral-detection thresholds in some endpoint agents (including S1 itself), causing the app to be quarantined immediately after the first export. Export now writes the file and logs its full path to the OUTPUT console instead of spawning a child process. Open exported files manually from the logged path.

#### Dependencies
- Bumped `customtkinter` (>= 5.2.2), `requests` (>= 2.32.3), `openpyxl` (>= 3.1.5), `Pillow` (>= 11.0.0).

### v1.3.1 — 2026-05-23
#### Bug Fixes
- **Exclusion paths with invisible Unicode characters** — Restore now scrubs U+200E (LTR mark), zero-width joiners, BOMs, etc. from exclusion `value`/`description` fields. Fixes destinations rejecting paths with `Invalid value <x> contains non-printable characters`.
- **Notification recipients payload shape** — `PUT /settings/recipients` now sends the list directly (was wrapped as `{"emails": [...]}`). Includes two fallback shapes to handle tenant variants. Fixes `data: dict_values(['emails']): Unknown field`.
- **Firewall rules with cross-console location bindings** — On `Invalid locations for this scope`, the migrator auto-retries with location fields stripped so the rule lands as location-agnostic. Operator gets a log warning to re-attach Locations manually.

#### Better Error Explanations
- "Cannot change firewall settings while inheriting from parent" → "Scope inherits from parent" with explicit decouple instructions.
- "Invalid locations for this scope" → dedicated explanation.
- "data: dict_values(['emails']): Unknown field" → dedicated explanation.

### v1.3.0 — 2026-05-22
#### New Features
- **Live DiffPanel on Restore page** — Side-by-side comparison of every backup node vs the live destination console. Shows identity (type, filterId/filterName, inherits, etc.) and per-element counts + sample names. Snapshots the destination before and after each node during restore so the operator can see exactly what changed.
- **Pinned-group preservation** — Groups with `type=pinned` on the source are now created as Pinned on the destination. Existing groups are converted via a multi-endpoint fallback chain with post-call verification.
- **Dynamic-group restoration by filter name** — Backup back-fills `filterName` on every dynamic group from the source console. Restore resolves the source filter name to the destination's matching saved-filter ID and binds the group accordingly. Per-site cache prevents repeated `/filters` lookups.
- **Resizable progress UI** — Progress table and DiffPanel sit in a draggable `PanedWindow`. Rows are numbered, paths shortened with hover-tooltips, Details column wraps, table auto-scrolls to the active row, mouse-wheel events propagate from any child widget.

#### Fixes
- **Dynamic groups silently restored as static** — `_resolve_dest_id` now overwrites an existing destination group's `filterId` when the source is dynamic and the destination is static.
- **`PUT /groups/{id}` rejects `type` field** — Restore no longer sends `type` on group updates (S1 infers it from `filterId` presence). Fixes `4000010 Validation Error :: data: type: Unknown field`.
- **Group create with `inherits=false`** — Now always creates with `inherits=true`; the per-node policy step decouples and pushes the source policy a moment later. Fixes `4000010 Policy should be delivered if it is not inherited`.
- **Config overrides rejected for missing scope** — Re-injects `data.scope` after `_clean_for_restore` strips it.
- **Unrecognised exclusion errors** — S1 API error extractor now reads `title + detail + code` from every error object. Per-item failure records keep the full message.
- **DV / saved-filter drift across consoles** — Restore matches by name against the destination's filters per site and substitutes the destination ID.

### v1.2.0 — 2026-05-08
#### New Features
- **Purple AI Page** — Natural language queries against SDL telemetry via GraphQL. Supports EDR, IDENTITY, CLOUD, NGFW, DATA_LAKE view selectors with configurable time windows and clickable suggested follow-up questions.
- **Unified Alerts Page** — Modern multi-source alert triage via UAM GraphQL API. Filter by status/severity/view, paginated listing, faceted counts, alert detail/notes/history/timeline, bulk triage (Resolve/In Progress), CSV export.
- **Connection Pooling** — `HTTPAdapter` with pool of 32 connections for better socket reuse during backup/restore.
- **429/5xx Retry** — All HTTP methods retry on rate limit (429) and server errors (5xx), honoring `Retry-After`.
- **Parallel Fan-out** — `get_many()` for concurrent independent GETs via ThreadPoolExecutor.
- **GraphQL Transport** — Shared `_gql()` method for Purple AI and Unified Alert Management.

### v1.1.2 — 2026-05-07
- DMG installer now includes an **Install & Launch** script that auto-removes the macOS quarantine flag
- Added a comprehensive **Troubleshooting** section to the README (macOS auth, connection errors, common issues)

### v1.1 — 2026-05-07
#### New Features
- **Set Defaults Dialog** — Edit `isDefault`, `expiration`, `unlimitedExpiration`, and `unlimitedLicenses` on accounts/sites/groups in the backup file before restoring
- **Default Site Override** — When restoring a site marked as default, detects existing default sites and prompts to override (with rename)
- **Smart Site Resolution** — When a site name doesn't match on the destination, detects broken/zombie sites (404), offers to map to the existing default site instead of failing
- **Live Restore Progress** — Shows step-by-step detail during resolve (`finding account…`, `looking up site…`) and element restore (`restoring star (12/566)…`)
- **Connection Validation** — Backup now verifies the console connection before starting; clear error on invalid/expired token
- **Auto-open Reports** — Exported HTML/Excel reports open automatically instead of showing a popup link

#### Fixes
- **0-node Backup Warning** — Backup with 0 nodes now shows a warning instead of a false success message
- **Shortened Error Messages** — Connection test and backup errors are truncated to prevent UI overflow
- **Site Update API** — Added `update_site` method for renaming sites and changing `isDefault` on the destination

### v1.0.1 — 2026-05-06
- Fixed sidebar width, centered window on launch
- Fixed Windows help button rendering
- Fixed paste button text
- Build improvements: xattr quarantine removal, auto-DMG creation

### v1.0.0 — 2026-05-06
- Initial release
- Full backup & restore for 26 element types
- Dual console connections with paste-from-ticket
- Mangle rename, auto-create sites/groups
- SKU mismatch detection and auto-fix
- HTML/Excel/JSON report generation
- 14 operations pages (Agents, Threats, STAR, DV, Ranger, etc.)
- macOS & Windows builds via GitHub Actions

## License

This software is provided **AS IS**, free of charge, for use by SentinelOne employees and authorized partners.

---

<p align="center">
  <strong>Built with ❤️ by Ran Jacobi</strong><br>
  <strong>SentinelOne Professional Services Team</strong>

</p>
