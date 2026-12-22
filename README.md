<p align="center">
  <img src="static/img/PustakamLogo.svg" width="96" alt="Pustakam logo">
</p>

<h1 align="center">Pustakam (पुस्तकम्)</h1>

<p align="center"><b>Your notes, your machine, your cloud.</b><br>
A local-first Markdown notebook for Linux and Windows, with two-way OneDrive sync and daily local backups.</p>

---

## 📜 The name

**पुस्तकम्** (*pustakam*, said "PUS-ta-kam") is Sanskrit for a **book**: a **manuscript**, or a **collection
of notes** and written leaves bound together. In ancient India a *pustaka* was literally a stack of palm-leaf or
birch-bark pages, strung on a cord and kept between two wooden covers: notes gathered, organised and preserved.

That is what this app is: a home for your notes, grouped into **notebooks**, written in Markdown, readable for
decades as plain `.md` files, and kept safe on your own computer, in your OneDrive, and in local backups.

## 🌟 At a glance

* **Local first.** Notes live in SQLite on your machine, plus a Markdown copy of every note. They work offline.
* **Sign in with your OS account.** Your Linux (PAM) or Windows password, so there are no extra accounts.
* **Read first, edit when you choose.** A clean reading view, and a split editor with live preview.
* **Math and chemistry.** KaTeX math (`$E=mc^2$`) and chemical formulae (`$\ce{2H2 + O2 -> 2H2O}$`).
* **Two-way OneDrive sync.** Sign in with your outlook.com / hotmail.com / msn.com account. Each notebook becomes a folder and each note a `.md` file.
* **Local backups.** Daily `.zip` backups to any folder (second disk, USB, NAS), plus **Back up now**.
* **Full backup and restore.** One command backs up the code and your notes. Another restores them on any machine and reinstalls ([details](#-full-backup-and-restore)).
* **Logs.** Sign-ins, syncs and every note change are written to plain-text logs.
* **Use it anywhere at home.** Open it over HTTPS from phones, tablets and other computers on your network, with a mobile-friendly layout.
* **Offline on trusted devices.** An encrypted copy of your notes that you can read and edit without a connection. It syncs both ways.
* **Versions.** The last 5 versions of every note, with what changed.
* **Cross-platform installers.** Debian/Ubuntu/MX, Fedora/RHEL/Rocky/Alma, openSUSE and Windows 10/11.

**Version:** `1.3` (successor of NoteVault; see [CHANGELOG](CHANGELOG.md)) · **Requires:** Python 3.11+ · **Security:** see [SECURITY](SECURITY.md)

---

## 📸 Screenshots

### Reading view
Notes open read-only, nicely typeset, with math and chemistry rendered.

![Reading view: notebooks, note list and a rendered note with chemistry and math](docs/screenshots/PustakamReadView2.png)

### Edit mode with live preview
Press **✏️ Edit**: Markdown on the left, live preview on the right, with a modern formatting toolbar (headings, lists,
links, tables, math `∑` and chemistry `⚗`) and a live line/column and word count.

![Edit mode: toolbar, Markdown source on the left, live preview with formulas on the right](docs/screenshots/PustakamEditLivePreview2.png)

### Find & replace
Press **Ctrl+F** (find) or **Ctrl+H** (replace) while editing. Every match is highlighted in the text.

![Find and replace panel with highlighted matches](docs/screenshots/PustakamFindReplace.png)

### The status bar

![Status bar: search, weather card, date and time, account button and version](docs/screenshots/PustakamStatusBar2.png)

<table>
<tr>
<td width="50%"><b>Weather</b>: click the card for the forecast, with a tab for each city.<br><br>
<img src="docs/screenshots/PustakamWeather2.png" alt="Weather popup with tabs for Cluj-Napoca, Perth and Salvador"></td>
<td width="50%"><b>Account menu</b>: who is signed in, sync status, <b>Sync now</b>, <b>Settings</b> and <b>Logout</b>.<br><br>
<img src="docs/screenshots/PustakamAccountMenu2.png" alt="Account menu opened from the status bar"></td>
</tr>
<tr>
<td width="50%"><b>Search</b>: type in the bottom-left box. Matching notes from every notebook appear at once.<br><br>
<img src="docs/screenshots/PustakamSearch2.png" alt="Searching for 'acid' shows the matching note"></td>
<td width="50%"><b>On a phone</b>: the note gets the whole screen; 📚 and ☰ slide in the notebooks and notes.<br><br>
<img src="docs/screenshots/PustakamMobile2.png" alt="Pustakam on a phone" width="300"></td>
</tr>
</table>

*(Screenshots use sample notes and a demo account.)*

---

## ✨ Features

| | |
|---|---|
| 📚 **Notebooks** | Each notebook gets its own icon, picked from its name (*Chemistry Lab* → ⚗️, *Travel* → ✈️, otherwise its initials) on a colour and pattern unique to that name. Right-click (or **⋯**) a notebook to **set it as default**, rename or delete it. The default notebook (★) opens first and new notes go there. |
| 👁️ **Read first** | Notes open in a clean reading view. Press **✏️ Edit** (or `E`, or double-click) to edit. |
| ✂️ **Split editor** | Editing shows Markdown on the left and a live preview on the right (stacked on narrow screens), with matching scroll. |
| 🛠️ **Modern toolbar** | Undo/redo, text style, bold/italic/strikethrough/code, lists, quote, link, image, table, code block, divider, math and chemistry, with tooltips, shortcuts and toggles. Lists continue when you press Enter. See [Editing notes](#️-editing-notes). |
| 🔍 **Find & replace** | **Ctrl+F / Ctrl+H** in the editor: highlighted matches, *3 of 12* counter, match case, whole word, regular expressions with `$1` groups, replace one or all (undoable). |
| ∑ **Math** | KaTeX: `$E=mc^2$`, `$$\int_0^1 x^2\,dx$$`, `\( … \)`, `\[ … \]`. |
| ⚗️ **Chemistry** | mhchem: `$\ce{H2SO4}$`, `$\ce{N2 + 3H2 <=> 2NH3}$`, or a bare `\ce{CO2}` anywhere in text. Units: `\pu{9.81 m/s^2}`. |
| ☁️ **OneDrive sync** | Two-way. Sign in with your outlook.com / hotmail.com / msn.com account, no app setup. Files you add to the OneDrive folder from the web or your phone become notes here. |
| 🧭 **Status bar** | Note search, weather for your cities, today's date in ISO format (`2026-11-24`), the **account menu** (sync, settings, logout) and the version. See [Using the status bar](#-using-the-status-bar). |
| 🔐 **OS sign-in** | Linux: PAM (your Linux password). Windows: your Windows password. Logs you out after inactivity. **Logout** is in the account menu. |
| 🔎 **Search & tags** | Full-text search (SQLite FTS5) and tag filtering. |
| 💾 **Local backup** | Daily at 21:00 to any folder you choose (second disk, USB drive, NAS), plus **Back up now** in Settings. The last 5 (configurable) are kept as `.zip` files holding the database and a Markdown copy of every note. |
| 🗄️ **Full backup & restore** | `PustakamFullBackup` (Linux `.sh` / Windows `.ps1`) saves the code and your notes as versioned `.tar.gz` files. `PustakamRestore` puts them back without overwriting anything (clashing items are renamed to `.existing`), then runs the installer. |

Keyboard: `Alt+N` new note · `E` edit · `Ctrl+S` save · `Ctrl+Enter` save and read · `Esc` back to reading.

---

## ✏️ Editing notes

Open a note and press **✏️ Edit** (or `E`). The toolbar, from left to right:

| Button | Does | Shortcut |
|---|---|---|
| ↶ ↷ | Undo / redo | `Ctrl+Z` / `Ctrl+Y` |
| **Paragraph ▾** | Text style: paragraph, Heading 1–4 (follows the line the cursor is on) | |
| **B** *I* ~~S~~ `<>` | Bold, italic, strikethrough, inline code. Press again to remove | `Ctrl+B` `Ctrl+I` `Ctrl+Shift+X` ``Ctrl+` `` |
| • 1. ☑ ❝ | Bulleted, numbered and task list, quote. Works on all selected lines; press again to remove | `Ctrl+Shift+8` `7` `9` `.` |
| 🔗 🖼 ▦ `{}` — | Link, image, table, code block, divider line | `Ctrl+K` (link), ``Ctrl+Shift+` `` (code block) |
| ∑ ∫ ⚗ ⇌ | Inline math `$…$`, math block `$$…$$`, chemical formula `$\ce{…}$`, chemical reaction | `Ctrl+M` (math) |
| 🔍 ⇄ | Find, Find & replace | `Ctrl+F`, `Ctrl+H` |
| ? | Markdown & shortcuts cheat sheet | |

On a Mac, use `⌘` instead of `Ctrl`. Hover over any button to see its name and shortcut.

**Smart editing**
* **Enter** in a list continues it (`- `, `1.` → `2.`, `- [ ]`); Enter on an empty item ends the list.
* **Tab / Shift+Tab** indents or outdents the selected lines.
* **Link:** select a URL and press 🔗 to get `[link text](url)`, or select text to get `[text](…)` with the address ready to type.
* `Ctrl+S` saves, `Ctrl+Enter` saves and goes back to reading, and `Esc` goes back to reading.

### 🔍 Find & replace

1. While editing, press **Ctrl+F** (or the 🔍 button). Type what you're looking for. All matches light up in the text and the
   counter shows e.g. **2 of 5**.
2. **Enter** / **↓** goes to the next match, **Shift+Enter** / **↑** to the previous one (also `F3` / `Shift+F3`).
3. Options in the box: **Aa** match case · **ab** whole word · **.\*** regular expression (`Alt+C`, `Alt+W`, `Alt+R`).
4. For **replace**, press **Ctrl+H** (or the **›** arrow): type the replacement, then **Replace** (`Enter`) for the current
   match or **All** (`Ctrl+Alt+Enter`) for every match. With regular expressions, `$1`, `$2` … insert captured groups.
   For example, find `H(\d)` and replace with `H_$1`.
5. Changed your mind? **Ctrl+Z** undoes a replace, including *Replace all*, in one step. **Esc** closes the box.

<img src="docs/screenshots/PustakamEditorHelp.png" alt="Markdown and shortcuts cheat sheet" width="560">

---

## 🧭 Using the status bar

The bar along the bottom of the window holds everything that isn't part of a note, from left to right:

| Part | What it does |
|---|---|
| ⌕ **Search notes…** | Full-text search across **all** notebooks (see below). |
| 🌦️ **Weather card** | Slides through your cities: icon, temperature, a short description and the local time. Click it for the forecast and to add cities (see below). |
| **2026-11-24** | Today's date in ISO 8601 format (year-month-day), with the time underneath on wide screens. |
| ● 👤 **your-name ▾** | The **account button**. The dot shows sync state: 🟢 synced/OK, 🟣 pulsing = syncing, 🟡 warning, 🔴 error, ⚪ not connected. Click it for the **account menu**. |
| **v1.3** | The Pustakam version you are running. |

**Account menu** (click your name):
* **Signed in as …**: the Linux or Windows account you signed in with.
* **Sync status**: the result of the last OneDrive sync, e.g. *Synced 21:15 — OneDrive ↑2 ↓1*. ↑ means uploaded and ↓ means downloaded.
* **⟳ Sync now**: sync with OneDrive immediately. Automatic sync also runs every 10 minutes.
* **⚙️ Settings**: OneDrive, local backup, logs, default notebook, server/LAN options.
* **⎋ Logout**: sign out. You are also logged out automatically after inactivity (15 minutes by default).

Keyboard users: focus the account button and press `Enter`, use `↑`/`↓` to move through the menu, and `Esc` to close it.

### 🔎 Searching your notes

1. Click **Search notes…** at the bottom left (on a phone, tap it and the notes list slides in).
2. Start typing. Results update as you type and include note titles **and** text from every notebook. The list header changes to *Search: …*.
3. Each word matches the start of words, so `chem` finds *chemistry* and *chemical*. Several words must **all** appear: `acid table` finds notes containing both.
4. Click a result to open it. To leave search, clear the box (the ✕ in the box, in most browsers) or click any notebook.

Tip: click a **#tag** under *Tags* (or on an open note) to list every note with that tag.

### 🌍 Adding weather for a city

The card shows one city at a time and slides to the next every 30 seconds. Click a **dot** to jump to a city.

1. **Click the card** to open the forecast. With no cities yet, the cursor is already in **🌍 Add city…** at the bottom left.
2. Type at least two letters, e.g. `Pune` or `Toronto`, and pick the right place from the suggestions; they show the region and country,
   so *Portland, Oregon* and *Portland, Maine* are easy to tell apart.
3. Your cities are **tabs** on the left. Each shows its local date and time, temperature, feels-like, today's high/low and chance of rain,
   humidity, wind, UV index, air quality (US AQI), sunrise and sunset. The background follows that city's weather, day and night.
4. **°C / °F** at the top right chooses which unit comes first.
5. **Drag tabs** to reorder them. To **remove** a city, click the **×** on its tab.

Up to 12 cities can be shown. Cities and units are saved on the server, so they appear in every browser you sign in from.
The offline app has no weather. Weather comes from [Open-Meteo](https://open-meteo.com) (free, no API key) and refreshes every 15 minutes.

---

## 📦 Install

### Linux: Debian family (Debian, Ubuntu, Mint, MX, siduction) and Red Hat family (Fedora, RHEL, Rocky, Alma)

```bash
git clone https://github.com/ggr03/Pustakam.git
cd Pustakam
./PustakamInstall.sh
```

The installer:
* finds **Python 3.11+**; if missing it installs it with apt, dnf, yum or zypper (the distro's `python3`, or the side-by-side
  `python3.11` package on Ubuntu 22.04, RHEL/Rocky/Alma 8–9 and openSUSE Leap),
* installs into `~/.local/share/pustakam` with a private Python environment,
* offers to **copy your NoteVault notes** and to stop the old NoteVault service (same port 5150),
* creates a **systemd user service** `pustakam` plus a daily backup timer, and enables lingering so it runs at boot.
  On systems without systemd user services it uses cron `@reboot` instead,
* optionally opens ports 5150 and 5151 in **firewalld** (Fedora/RHEL) or **ufw** (Ubuntu) for other devices on your network,
* adds a "Pustakam" launcher to your applications menu.

```bash
systemctl --user status pustakam        # status
systemctl --user restart pustakam       # restart
journalctl --user -u pustakam -f        # logs
```

Uninstall: `~/.local/share/pustakam/PustakamUninstall.sh` (your notes are kept unless you type `DELETE`).

### Windows 10 / 11

Download or clone the repository, then in PowerShell, from the `Pustakam` folder:

```powershell
powershell -ExecutionPolicy Bypass -File .\PustakamInstall.ps1
```

* Finds **Python 3.11+** (offers `winget install Python.Python.3.12` if missing).
* Installs into `%LOCALAPPDATA%\Pustakam`, data in `%USERPROFILE%\.pustakam`.
* Registers a hidden **Task Scheduler** task `Pustakam` that starts when you log on
  (`-RunAtStartup` starts it at boot, before log-on; Windows asks for your password once).
* Registers `Pustakam Backup` (daily 21:00) and a Start-menu shortcut.
* `-OpenFirewall` (as Administrator) allows other devices on your private network.

Uninstall: `powershell -ExecutionPolicy Bypass -File "%LOCALAPPDATA%\Pustakam\PustakamUninstall.ps1"`

### Sign in

Open **http://localhost:5150** and sign in with the operating-system account that runs Pustakam.
Other accounts are refused because the notes belong to that account. To allow more, list them in
`~/.pustakam/config.json` → `"allowed_users": ["name"]`.

* **Windows, Microsoft account:** username `MicrosoftAccount\you@outlook.com` and your account password. A Windows Hello PIN cannot be used.
* **Linux:** the PAM service is `login` (change `"pam_service"` in `config.json` if your distro needs another).

---

## ☁️ OneDrive sync setup

### Microsoft OneDrive: just sign in
No setup. In **Settings → Microsoft OneDrive**, choose the folder, then click **Sign in with Microsoft** and log in with your
**outlook.com, hotmail.com, live.com or msn.com** account (work/school accounts work too).
Pustakam uses [rclone](https://rclone.org), a widely used open-source sync tool, for OneDrive, so Microsoft's consent page names
the app **rclone**. The installer downloads the official rclone build (SHA-256 verified) into Pustakam's own folder.
The OneDrive token is stored in `~/.pustakam/rclone.conf` (chmod 600), separate from any rclone setup of your own.

After you approve access, Pustakam **tests the connection automatically**: it checks your account,
creates or opens the folder, and writes, reads and deletes a test file. Use **🧪 Test** at any time.

> **OneDrive sign-in from another device:** Microsoft sends you back to a `localhost` address, which on that
> device shows "can't be reached". Copy that page's full address and paste it into the box that appears under the
> provider in Settings; Pustakam finishes the sign-in on the server.

### How two-way sync works

```
<your folder>/                    e.g. OneDrive/Pustakam   or   OneDrive/Documents/Notes/Pustakam
├── Loose note.md                 notes without a notebook
├── Chemistry Lab/                each notebook = a sub-folder
│   ├── Acids and Bases.md        each note = a .md file (title = file name)
│   └── Shopping.txt              .md, .markdown and .txt files you add become notes
└── Travel Plans/
```

* New, edited, renamed, moved and deleted notes and notebooks sync both ways.
* If a note changed **on both sides** since the last sync, your local version is kept and the cloud
  version is saved as a separate note named `… (conflict OneDrive 2026-11-24 2015)`.
* Deleted notes go to the OneDrive recycle bin, never permanently deleted.
* **Safety stop:** if most linked notes suddenly disappear from the cloud (wrong account, folder moved),
  the sync stops instead of deleting them locally. Use **Reset link** in Settings if that was intended.
* Automatic sync runs every 10 minutes (change it in Settings, `0` = manual only), and the **⟳ Sync** button
  in the status bar syncs right away.
* Only the top level and first-level folders are synced. Deeper sub-folders are ignored.

---

## 📱 Other devices, HTTPS and offline notes

### Connect a device (once per device)
1. On the device, open **`http://<computer>:5150/setup`**. Settings → *Server & LAN access* shows the exact address.
2. Download the certificate, compare its fingerprint with the one in Settings, and install it. The page explains how for
   Android, iPhone/iPad, Windows, Mac, Linux and Firefox. If the device cannot open port 5150, open
   `https://<IP address>:5151/setup` instead, continue past the browser's warning, and compare the fingerprint with extra care.
3. Open **`https://<computer>.local:5151`** and sign in with the operating-system account that runs Pustakam.

Use the `.local` name rather than the IP address: passkeys only work with a name, and the browser keeps the offline notes (and the
6-digit code) separately for each address. On the computer itself,
`http://localhost:5150` works as before.

### Trust a device for offline notes
1. On the device: **Settings → Offline notes on this device**. Choose which notebooks, where to store them, and how to unlock
   them: fingerprint, face or device PIN, or a passphrase.
2. The device shows a **6-digit code**. Enter it under **Settings → Trusted devices** on the computer that runs Pustakam, or on a
   device that is already trusted.
3. Open the offline app (`/offline`) and add it to the home screen.

You can read, search, write, edit and delete notes without a connection. Changes sync when Pustakam can be reached. If a note was
changed in both places, the server's text stays and yours is added as *"… (conflict <device> <date>)"*. Importing files, weather,
OneDrive and earlier versions need the online version.

* **Storage:** the browser's private storage, or a folder you pick. Safari and Firefox do not offer the folder. The files in it are encrypted.
* **Several browsers on one device:** choose *This device is already trusted in another browser*. The passkey belongs to the device,
  so it appears as one device. If your passkeys are synced by Google, Apple or Microsoft, the new browser needs approval too.
* **Lost device:** *Revoke* it. It can no longer sync, and its notes are erased the next time it connects. Until then they stay on it, encrypted.
* **Time limit:** offline notes lock when a device has not synced for 14 days (adjustable).
* **Without a screen on the server:** `PustakamDevices.py list`, `approve <code>`, `revoke <id>`.

### The certificate
Pustakam creates a private certificate authority that can only vouch for this computer. The server certificate is valid for 90 days
and is renewed in the background 30 days before it expires, or when the computer's address changes; devices notice nothing.
**Settings → HTTPS certificate** shows its status and has *Renew now*. As a script, with Pustakam's Python:

```bash
~/.local/share/pustakam/venv/bin/python ~/.local/share/pustakam/app/PustakamCerts.py status   # or: check, renew
```

Keep `~/.pustakam/certs` private. Backups leave it out: after moving to a new computer, every device installs the new certificate once.

## 🕘 Versions
Each save that changes a note's title, text or tags keeps the previous state, up to **5 versions**. Click **🕘** on a note to see who
changed it and when, what was added and removed, and to **restore** a version. The same versions are files in
`~/.pustakam/versions/<notebook>/<note>/<date>_<time>_….md`.

## 📁 Where things are stored

Your **notes and settings** live in a `.pustakam` folder in your home folder; the **program** is installed separately,
so reinstalling or upgrading never touches your notes.

### 🐧 Linux

| What | Location |
|---|---|
| Notes database (notes, notebooks, tags, sync state) | `~/.pustakam/pustakam.db` |
| Markdown copy of every note | `~/.pustakam/notes/` |
| Settings | `~/.pustakam/config.json` (chmod 600) |
| Earlier versions of notes | `~/.pustakam/versions/<notebook>/<note>/` |
| Certificates and their private keys | `~/.pustakam/certs/` (chmod 700) |
| OneDrive sign-in (rclone) | `~/.pustakam/rclone.conf` (chmod 600) |
| Local backups (default; change in Settings) | `~/.pustakam/backups/pustakam-backup-1.zip` (newest) … `-5.zip` |
| Logs | `~/.pustakam/Logs/` with `connection.log`, `sync.log`, `notes.log`, `backup.log` |
| Program | `~/.local/share/pustakam/app/` |
| Python environment | `~/.local/share/pustakam/venv/` |
| rclone (for OneDrive) | `~/.local/share/pustakam/bin/rclone` (or the system `rclone`) |
| Background service | `~/.config/systemd/user/pustakam.service` |
| Daily backup timer (21:00) | `~/.config/systemd/user/pustakam-backup.timer` (+ `.service`) |
| Apps-menu launcher | `~/.local/share/applications/pustakam.desktop` |
| Uninstaller | `~/.local/share/pustakam/PustakamUninstall.sh` |

### 🪟 Windows

| What | Location |
|---|---|
| Notes database (notes, notebooks, tags, sync state) | `%USERPROFILE%\.pustakam\pustakam.db` (e.g. `C:\Users\you\.pustakam\…`) |
| Markdown copy of every note | `%USERPROFILE%\.pustakam\notes\` |
| Settings | `%USERPROFILE%\.pustakam\config.json` |
| Earlier versions of notes | `%USERPROFILE%\.pustakam\versions\` |
| Certificates and their private keys | `%USERPROFILE%\.pustakam\certs\` |
| OneDrive sign-in (rclone) | `%USERPROFILE%\.pustakam\rclone.conf` |
| Local backups (default; change in Settings) | `%USERPROFILE%\.pustakam\backups\pustakam-backup-1.zip` (newest) … `-5.zip` |
| Logs | `%USERPROFILE%\.pustakam\Logs\` with `connection.log`, `sync.log`, `notes.log`, `backup.log`, `server.log` |
| Program | `%LOCALAPPDATA%\Pustakam\app\` (e.g. `C:\Users\you\AppData\Local\Pustakam\app\`) |
| Python environment | `%LOCALAPPDATA%\Pustakam\venv\` |
| rclone (for OneDrive) | `%LOCALAPPDATA%\Pustakam\bin\rclone.exe` (or a system `rclone`) |
| Background service | Task Scheduler task **`Pustakam`** (runs `pythonw.exe PustakamApp.py` at log-on, or at start-up with `-RunAtStartup`) |
| Daily backup (21:00) | Task Scheduler task **`Pustakam Backup`** |
| Start-menu shortcut | `%APPDATA%\Microsoft\Windows\Start Menu\Programs\Pustakam.url` |
| Firewall rule (optional) | Windows Defender Firewall rule **`Pustakam`** (TCP 5150 and 5151, private networks) |
| Uninstaller | `%LOCALAPPDATA%\Pustakam\PustakamUninstall.ps1` |

### Logs and backups

* **Logs:** `connection.log` records sign-ins and OneDrive connect/tests. `sync.log` records every sync action. `notes.log`
  records every note or notebook created, edited, moved or deleted (titles only, never note text). `backup.log` records backups.
  Each is capped at 2 MB with 5 rotations, and you can read them in **Settings → 📜 Logs**.
* **Daily backups:** `PustakamBackup.py` keeps the last 5 zips of your notes in `~/.pustakam/backups`. It runs at
  21:00 every day, or when you click **Back up now**. To restore one by hand: stop Pustakam (`systemctl --user stop pustakam`,
  or `Stop-ScheduledTask Pustakam` on Windows), unzip `pustakam.db` from the backup into the `.pustakam` folder, then
  start it again.

### 💾 Full backup and restore

For a copy you can restore anywhere, even on a new machine, there are two more scripts. Each has a `.sh` launcher
for Linux and a `.ps1` one for Windows. The installers don't run them.

**Full backup** (safe while Pustakam is running):

```bash
./PustakamFullBackup.sh --note "what changed"
```

On Windows: `powershell -ExecutionPolicy Bypass -File .\PustakamFullBackup.ps1`. The backup folder is kept in
`~/.pustakam/config.json` as `"release_backup": {"dir": "..."}`. The first run asks for it and saves it, and
`--backup-dir` or `PUSTAKAM_RELEASE_BACKUP_DIR` override it for one run. Each run writes these files, named
`<project>-v<version>-<ISO date>`, with relative paths inside:

| File | What |
|---|---|
| `Pustakam-v<version>-<date>.tar.gz` | The code, text files only. Once per version: if that version is already backed up, it's skipped. |
| `PustakamDB-v<version>-<date>.tar.gz` | Your notes: `pustakam.db`, the `notes/` Markdown mirror and `config.json`. One per day, replaced only if something changed. |
| `about-this-backup-Pustakam.txt` | Log of every backup, newest first. A copy is also inside the code backup. |
| `PustakamRestore.py` / `.sh` / `.ps1` | The restore script, so a restore can run straight from the backup folder. |

The OneDrive token (`rclone.conf`), sign-in keys and logs are never included.

**Restore**, from the backup folder or the Pustakam folder:

```bash
./PustakamRestore.sh
```

On Windows: `powershell -ExecutionPolicy Bypass -File .\PustakamRestore.ps1`. It:

1. Lists the code and data backups and asks which to restore (newest by default; either can be skipped).
2. Checks whether Pustakam is running. If it is, it asks you to stop it, shows the command, and can stop it for you.
3. Asks which folder to restore the code into (your Pustakam source folder) and the data into (`~/.pustakam`).
   It says whether each folder is empty, and whether the database there is in sync with the backup.
4. Lists everything that has the same name as something in the backup. Those items are renamed, not overwritten:
   `notes/` becomes `notes.existing/` and `pustakam.db` becomes `pustakam.db.existing` (`-2`, `-3` … if that name
   is taken). Everything else, such as `rclone.conf` and `Logs/`, is left alone.
5. Restores the backups, then runs `PustakamInstall.sh` / `.ps1` from the code folder.

Options: `--list`, `--backup-dir`, `--target`, `--data-dir`, `--code FILE|none`, `--data FILE|none`, `--no-install`,
and `--yes` (no questions). With `--yes` it refuses to run while Pustakam is running.

See [`PustakamFileStructure.txt`](PustakamFileStructure.txt) for the source layout.

## 🧰 Requirements

**Python 3.11 or newer**, `flask`, `requests`, `waitress`, `cheroot`, `cryptography`, `webauthn`, and `python-pam` (Linux only); see `PustakamRequirements.txt`. rclone 1.58+ for OneDrive (installed by the installers via `PustakamGetRclone.py`).
marked, DOMPurify, KaTeX (+ mhchem) and highlight.js are included in `static/vendor`, so notes display fully without the internet.
Only the weather needs a connection; it comes from [Open-Meteo](https://open-meteo.com) (no API key).

## 📄 License

Pustakam is released under the [MIT License](LICENSE): free to use, copy, modify and share, with no warranty.
It talks to [rclone](https://rclone.org) (MIT) and loads [marked](https://marked.js.org), [DOMPurify](https://github.com/cure53/DOMPurify),
[KaTeX](https://katex.org), [highlight.js](https://highlightjs.org) and [Flask](https://flask.palletsprojects.com), each under its own open-source licence.
