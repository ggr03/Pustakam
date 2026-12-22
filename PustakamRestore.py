#!/usr/bin/env python3
"""
Restore Pustakam (code and/or notes) from backups made by PustakamFullBackup,
then run the installer.

    ./PustakamRestore.sh                        Linux
    .\\PustakamRestore.ps1                      Windows
    python PustakamRestore.py [--backup-dir DIR] [--list]

PustakamFullBackup copies this script into the backup folder, so it can run from
there, also on a new machine. It needs only Python (standard library).

 1. Lists the code and data backups to pick from (newest first; either can be skipped).
 2. Checks whether Pustakam is running and asks you to stop it first.
 3. Asks for the folder to restore the code into (your Pustakam source folder)
    and the data folder (~/.pustakam), says whether each is empty, and lists
    what would be overwritten.
 4. Items with the same names as ones in the backup are renamed, not deleted:
    notes/ -> notes.existing/, pustakam.db -> pustakam.db.existing (-2, -3 ...).
    Everything else (logs, rclone.conf, venv ...) is left alone.
 5. Restores, then runs PustakamInstall.sh / .ps1 from the code folder.
"""
from __future__ import annotations

import sys

if sys.version_info < (3, 8):
    sys.exit("Python 3.8 or newer is needed.")

import argparse
import configparser
import datetime
import fnmatch
import hashlib
import io
import json
import os
import re
import shutil
import sqlite3
import ssl
import subprocess
import tarfile
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

IS_WINDOWS = sys.platform.startswith("win")
IS_MACOS = sys.platform == "darwin"
SRC_DIR = Path(__file__).resolve().parent

# ===================================================================== Pustakam settings
PROJECT = "Pustakam"
DB_PREFIX = "PustakamDB"
DB_FILE = "pustakam.db"
DATA_ITEMS = ("notes", "config.json")          # kept with the database in the data backup
APP_SCRIPT = "PustakamApp.py"
HTTP_MARKER = "Pustakam"
DEFAULT_PORT = 5150
LOG_NAME = "about-this-backup-Pustakam.txt"
RESTORE_FILES = ("PustakamRestore.py", "PustakamRestore.sh", "PustakamRestore.ps1")
BACKUP_DIR_ENV = "PUSTAKAM_RELEASE_BACKUP_DIR"
VERSION_FILE = "PustakamConfig.py"
TEXT_ONLY = True        # code backups hold text files only (README screenshots are on GitHub)
CODE_EXCLUDE = (
    ".git", "venv", ".venv", "__pycache__", "*.pyc", "*.pyo", "node_modules",
    "*.db", "*.db-wal", "*.db-shm", "config.json", "rclone.conf", ".sessions.json", ".secret_key", "*.pem", "*.key", "certs/*",
    "*.log", "Logs", "backups", "bin",
    "*.existing", "*.existing-*", "*.partial", ".DS_Store", "Thumbs.db",
)
LOG_HEADER = """\
ABOUT THIS BACKUP: Pustakam (पुस्तकम्) code base and notes
==========================================================
Backups are listed newest first. Names: <Project>-v<version>-<ISO date>.tar.gz; paths inside are relative.
  Pustakam-v<version>-<date>.tar.gz     the code, text files only. Excluded: README screenshots
      (on GitHub), .git, Python virtual environments, __pycache__, emulators, data and logs.
  PustakamDB-v<version>-<date>.tar.gz   your notes: pustakam.db, the notes/ Markdown mirror and
      config.json (settings). Sign-in keys and the OneDrive token (rclone.conf) are not included.
Restore: run PustakamRestore.sh (Linux) or PustakamRestore.ps1 (Windows) from this folder; it asks
         where to restore to and then runs the installer.

"""


def data_dir() -> Path:
    return Path(os.environ.get("PUSTAKAM_DATA_DIR") or Path.home() / ".pustakam")


def default_data_dir() -> Path:
    return data_dir()


def _config_path() -> Path:
    return data_dir() / "config.json"


def _load_config() -> dict:
    try:
        with open(_config_path(), encoding="utf-8") as f:
            cfg = json.load(f)
        return cfg if isinstance(cfg, dict) else {}
    except (OSError, ValueError):
        return {}


def get_setting(key: str) -> str:
    section = _load_config().get("release_backup")
    return str(section.get(key) or "") if isinstance(section, dict) else ""


def save_setting(key: str, value: str) -> None:
    """Store in config.json under "release_backup", keeping everything else."""
    cfg = _load_config()
    section = cfg.get("release_backup") if isinstance(cfg.get("release_backup"), dict) else {}
    section[key] = value
    cfg["release_backup"] = section
    path = _config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)
    if not IS_WINDOWS:
        os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def settings_location() -> str:
    return f'{_config_path()}  ("release_backup": {{"dir": ...}})'


def app_port() -> int:
    try:
        return int(_load_config().get("port") or DEFAULT_PORT)
    except (TypeError, ValueError):
        return DEFAULT_PORT


def stop_commands(pids: list) -> list:
    if IS_WINDOWS:
        return [["powershell", "-NoProfile", "-Command", "Stop-ScheduledTask -TaskName Pustakam"]] + \
               [["taskkill", "/PID", str(p), "/F"] for p in pids]
    if shutil.which("systemctl") and subprocess.run(
            ["systemctl", "--user", "is-active", "--quiet", "pustakam.service"]).returncode == 0:
        return [["systemctl", "--user", "stop", "pustakam.service"]]
    return [["kill", str(p)] for p in pids]


def default_code_dir() -> Path:
    saved = get_setting("source_dir")
    if saved:
        return Path(saved)
    if (SRC_DIR / "PustakamInstall.sh").exists():
        return SRC_DIR
    return Path.home() / "Pustakam"


def after_data_restore(folder: Path) -> None:
    if not IS_WINDOWS and (folder / "config.json").exists():
        os.chmod(folder / "config.json", 0o600)


def installer_command(code_dir: Path, assume_yes: bool) -> list | None:
    if IS_WINDOWS:
        ps1 = code_dir / "PustakamInstall.ps1"
        return (["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps1)]
                + (["-Yes"] if assume_yes else [])) if ps1.exists() else None
    sh = code_dir / "PustakamInstall.sh"
    return (["bash", str(sh)] + (["--yes"] if assume_yes else [])) if sh.exists() else None

# ===================================================================== engine
# Everything below is the same for every project; only the settings above differ.

CODE_RE = re.compile(rf"^{PROJECT}-v(?P<ver>.+)-(?P<date>\d{{4}}-\d{{2}}-\d{{2}})\.tar\.gz$")
DATA_RE = re.compile(rf"^{DB_PREFIX}-v(?P<ver>.+)-(?P<date>\d{{4}}-\d{{2}}-\d{{2}})\.tar\.gz$")
SUFFIX = ".existing"
DB_SIDECARS = (DB_FILE + "-wal", DB_FILE + "-shm")
_SERVER_CMD = re.compile(rf"""^\S*pythonw?[\d.]*(\.exe)?["']?\s+(-\S+\s+)*\S*{re.escape(APP_SCRIPT)}["']?(\s|$)""",
                         re.IGNORECASE)


class Cancelled(Exception):
    pass


def ask(question: str, default: str = "") -> str:
    hint = f" [{default}]" if default else ""
    try:
        reply = input(f"{question}{hint}: ").strip().strip('"')
    except EOFError:
        raise Cancelled("no input")
    return reply or default


def confirm(question: str, default: bool, assume_yes: bool = False) -> bool:
    if assume_yes:
        return True
    if not sys.stdin.isatty():
        raise Cancelled(f"'{question}' needs an answer; run it in a terminal, or add --yes")
    reply = ask(f"{question} {'[Y/n]' if default else '[y/N]'}").lower()
    return default if not reply else reply.startswith("y")


# ---------------------------------------------------------------- backups

def find_backups(folder: Path, pattern: re.Pattern) -> list[Path]:
    """Newest first: by the date in the name, then by file time."""
    if not folder.is_dir():
        return []
    found = [p for p in folder.iterdir() if pattern.match(p.name)]
    return sorted(found, key=lambda p: (pattern.match(p.name)["date"], p.stat().st_mtime), reverse=True)


def choose(kind: str, backups: list[Path], given: str | None, assume_yes: bool) -> Path | None:
    if given:
        if given.lower() == "none":
            return None
        p = Path(given).expanduser()
        if not p.exists() and backups:
            p = backups[0].parent / given
        if not p.exists():
            raise Cancelled(f"{kind} backup not found: {given}")
        return p
    if not backups:
        print(f"No {kind} backups found.")
        return None
    if assume_yes:
        return backups[0]
    print(f"\n{kind.capitalize()} backups (newest first):")
    for i, b in enumerate(backups, 1):
        print(f"  {i}. {b.name}  ({b.stat().st_size:,} bytes)")
    print(f"  0. don't restore the {kind}")
    while True:
        reply = ask(f"Restore which {kind} backup", "1")
        if reply.isdigit() and 0 <= int(reply) <= len(backups):
            return backups[int(reply) - 1] if int(reply) else None
        print("  Type one of the numbers above.")


def code_members(archive: Path) -> tuple[str, list[str]]:
    """(top folder inside the archive, names directly under it)."""
    with tarfile.open(archive, "r:gz") as tar:
        names = tar.getnames()
    roots = {n.split("/", 1)[0] for n in names}
    if len(roots) != 1:
        raise Cancelled(f"{archive.name} doesn't look like a {PROJECT} code backup")
    root = roots.pop()
    tops = sorted({n.split("/")[1] for n in names if n.count("/") >= 1 and n.split("/")[1]})
    if APP_SCRIPT not in tops:
        raise Cancelled(f"{archive.name} has no {APP_SCRIPT}; not a {PROJECT} code backup")
    return root, tops


def data_members(archive: Path) -> list[str]:
    """Names directly under the data folder that the backup holds."""
    with tarfile.open(archive, "r:gz") as tar:
        names = tar.getnames()
    if DB_FILE not in names:
        raise Cancelled(f"{archive.name} has no {DB_FILE}; not a {PROJECT} data backup")
    return sorted({n.split("/", 1)[0] for n in names})


def _safe_extract(tar: tarfile.TarFile, dest: Path, members) -> None:
    if hasattr(tarfile, "data_filter"):         # Python 3.11.4+: blocks ../ and absolute paths
        tar.extractall(dest, members=members, filter="data")
        return
    base = str(dest.resolve())
    for m in members:
        if not str((dest / m.name).resolve()).startswith(base) or m.issym() or m.islnk():
            raise Cancelled(f"unsafe path in backup: {m.name}")
    tar.extractall(dest, members=members)


def extract_code(archive: Path, root: str, target: Path) -> None:
    with tarfile.open(archive, "r:gz") as tar:
        members = []
        for m in tar.getmembers():
            if m.name == root or not m.name.startswith(root + "/"):
                continue
            m.name = m.name[len(root) + 1:]      # Project/x.py -> x.py
            members.append(m)
        _safe_extract(tar, target, members)


def extract_data(archive: Path, target: Path) -> None:
    with tarfile.open(archive, "r:gz") as tar:
        _safe_extract(tar, target, tar.getmembers())


# ---------------------------------------------------------------- database comparison

def fingerprint(db: Path) -> str | None:
    try:
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        try:
            if con.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                return None
            h = hashlib.sha256()
            for line in con.iterdump():
                h.update(line.encode("utf-8", "surrogatepass"))
            return h.hexdigest()
        finally:
            con.close()
    except sqlite3.Error:
        return None


def compare_db(current: Path, archive: Path) -> str:
    if not current.exists():
        return "no database there yet"
    # Read the change time before opening: opening a WAL DB touches -wal/-shm.
    changed = max(p.stat().st_mtime for p in (current, Path(f"{current}-wal")) if p.exists())
    with tempfile.TemporaryDirectory() as tmp, tarfile.open(archive, "r:gz") as tar:
        member = tar.getmember(DB_FILE)
        _safe_extract(tar, Path(tmp), [member])
        theirs, taken = fingerprint(Path(tmp) / DB_FILE), member.mtime
    mine = fingerprint(current)
    if mine is None:
        return "the current database is damaged or unreadable; restoring it is recommended"
    if mine == theirs:
        return "in sync: the current database holds the same data as the backup"
    if changed > taken:
        return ("OUT OF SYNC: the current database has NEWER changes than the backup "
                f"(changed {datetime.datetime.fromtimestamp(changed):%Y-%m-%d %H:%M}, backup taken "
                f"{datetime.datetime.fromtimestamp(taken):%Y-%m-%d %H:%M}); it will be kept as "
                f"{DB_FILE}{SUFFIX}")
    return "OUT OF SYNC: the backup is newer than the current database"


# ---------------------------------------------------------------- running instances

def processes() -> list[tuple[int, str]]:
    """(pid, command line) of every Python process running the app."""
    found: list[tuple[int, str]] = []
    try:
        if IS_WINDOWS:
            ps = (f"Get-CimInstance Win32_Process | Where-Object {{ $_.CommandLine -like '*{APP_SCRIPT}*' }} "
                  "| Select-Object ProcessId, CommandLine | ConvertTo-Json -Compress")
            out = subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                                 capture_output=True, text=True, timeout=60).stdout.strip()
            rows = json.loads(out) if out else []
            rows = [rows] if isinstance(rows, dict) else rows
            found = [(int(r["ProcessId"]), r.get("CommandLine") or "") for r in rows]
        else:
            out = subprocess.run(["ps", "-eo", "pid=,args="], capture_output=True, text=True,
                                 timeout=30).stdout
            for line in out.splitlines():
                pid, _, cmd = line.strip().partition(" ")
                if pid.isdigit():
                    found.append((int(pid), cmd))
    except (OSError, subprocess.SubprocessError, ValueError):
        return []
    return [(pid, cmd) for pid, cmd in found if pid != os.getpid() and _SERVER_CMD.search(cmd)]


def _answers_on(port: int) -> bool:
    ctx = ssl.create_default_context()
    ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE      # self-signed is fine here
    for scheme in ("http", "https"):
        try:
            with urllib.request.urlopen(f"{scheme}://127.0.0.1:{port}/", timeout=3, context=ctx) as r:
                if HTTP_MARKER in r.read(400_000).decode("utf-8", "replace"):
                    return True
        except urllib.error.HTTPError as e:
            try:
                if HTTP_MARKER in e.read(400_000).decode("utf-8", "replace"):
                    return True
            except OSError:
                pass
        except (OSError, ValueError):
            pass
    return False


def find_running() -> list[str]:
    found = []
    port = app_port()
    if _answers_on(port):
        found.append(f"{PROJECT} answering on port {port}")
    for pid, cmd in processes():
        found.append(f"process {pid}: {cmd[:120]}")
    return found


def wait_until_stopped(assume_yes: bool) -> None:
    while True:
        running = find_running()
        if not running:
            return
        print(f"\n{PROJECT} is already running:")
        for r in running:
            print(f"  - {r}")
        cmds = stop_commands([pid for pid, _ in processes()])
        print("Please stop it before restoring" + (", for example with:" if cmds else "."))
        for c in cmds:
            print("    " + " ".join(c))
        if assume_yes or not sys.stdin.isatty():
            raise Cancelled(f"{PROJECT} is running; stop it and run the restore again")
        reply = ask("Press Enter once it's stopped, [s] to stop it for you, or [q] to cancel").lower()
        if reply.startswith("q"):
            raise Cancelled("cancelled")
        if reply.startswith("s"):
            for c in cmds:
                subprocess.run(c)
            time.sleep(2)


# ---------------------------------------------------------------- folders

def plan_renames(folder: Path, names: list[str], taken: set | None = None) -> list[tuple[Path, Path]]:
    """(existing, new name) for every name that already exists in folder."""
    plan, taken = [], taken if taken is not None else set()
    for name in names:
        p = folder / name
        if (p.exists() or p.is_symlink()) and p not in taken:
            aside, n = folder / f"{name}{SUFFIX}", 2
            while aside.exists() or aside.is_symlink():
                aside, n = folder / f"{name}{SUFFIX}-{n}", n + 1
            plan.append((p, aside))
            taken.add(p)
    return plan


def describe(folder: Path, renames: list[tuple[Path, Path]], what: str) -> None:
    contents = sorted(p.name for p in folder.iterdir()) if folder.exists() else []
    if not folder.exists():
        print(f"{what}: {folder} doesn't exist yet; it will be created.")
    elif not contents:
        print(f"{what}: {folder} is empty.")
    else:
        print(f"{what}: WARNING, {folder} is not empty ({len(contents)} items).")
    mine = [(s, d) for s, d in renames if s.parent == folder]
    if mine:
        print(f"  {len(mine)} existing item(s) have the same name as something in the backup.")
        print("  They will be RENAMED, not overwritten or deleted:")
        for src, dst in mine:
            print(f"    {src.name}{'/' if src.is_dir() else ''}  ->  {dst.name}")
        others = len(contents) - len(mine)
        if others > 0:
            print(f"  The other {others} item(s) aren't in the backup and stay as they are.")
    elif contents:
        print("  Nothing there has the same name as anything in the backup; nothing gets overwritten.")


def pick_folder(label: str, given: str | None, default: Path, assume_yes: bool) -> Path:
    if given:
        folder = Path(given).expanduser()
    elif assume_yes:
        folder = default
    else:
        folder = Path(ask(f"\n{label}", str(default))).expanduser()
    folder = folder.resolve()
    if folder.exists() and not folder.is_dir():
        raise Cancelled(f"{folder} is a file, not a folder")
    return folder


# ---------------------------------------------------------------- main

def restore(args) -> int:
    folder = Path(args.backup_dir).expanduser() if args.backup_dir else Path(__file__).resolve().parent
    if not (find_backups(folder, CODE_RE) or find_backups(folder, DATA_RE)):
        if args.backup_dir or args.yes:
            raise Cancelled(f"no {PROJECT} backups in {folder}")
        folder = Path(ask(f"Folder that holds the {PROJECT} backups")).expanduser()
    codes, datas = find_backups(folder, CODE_RE), find_backups(folder, DATA_RE)
    print(f"{PROJECT} backups in {folder}: {len(codes)} code, {len(datas)} data")
    if args.list:
        for b in codes + datas:
            print(f"  {b.name}  ({b.stat().st_size:,} bytes)")
        return 0
    if not codes and not datas:
        raise Cancelled(f"no {PROJECT} backups in {folder}")

    code = choose("code", codes, args.code, args.yes)
    data = choose("data", datas, args.data, args.yes)
    if not code and not data:
        print("Nothing to restore.")
        return 0
    root, tops = code_members(code) if code else ("", [])
    data_names = data_members(data) if data else []

    if not args.ignore_running:
        wait_until_stopped(args.yes)

    code_dir = pick_folder(f"Restore the code into which folder", args.target,
                           default_code_dir(), args.yes) if code else None
    if code is None:
        code_dir = Path(args.target).expanduser().resolve() if args.target else default_code_dir()
    data_folder = pick_folder("Restore the data into which folder", args.data_dir,
                              default_data_dir(), args.yes) if data else None

    renames: list[tuple[Path, Path]] = []
    taken: set = set()
    if code:
        renames += plan_renames(code_dir, tops, taken)
    if data:
        # A database's -wal/-shm must never be paired with a different DB file,
        # so they are set aside too, even though backups don't contain them.
        renames += plan_renames(data_folder, data_names + list(DB_SIDECARS), taken)

    for d in filter(None, (code_dir if code else None, data_folder)):
        probe = d if d.exists() else d.parent
        if not os.access(probe, os.W_OK):
            raise Cancelled(f"no permission to write to {probe}; run this as a user who can write there")

    print()
    if code:
        describe(code_dir, renames, "Code")
    if data:
        describe(data_folder, renames, "Data")
        print(f"  Database: {compare_db(data_folder / DB_FILE, data)}")

    print("\nAbout to restore:")
    if code:
        print(f"  code  {code.name}  ->  {code_dir}")
    if data:
        print(f"  data  {data.name}  ->  {data_folder}")
    if not confirm("Go ahead?", default=not renames, assume_yes=args.yes):
        print("Nothing changed.")
        return 0

    for d in filter(None, (code_dir if code else None, data_folder)):
        d.mkdir(parents=True, exist_ok=True)
    for src, dst in renames:
        src.rename(dst)
        print(f"  renamed   {src} -> {dst.name}")
    if code:
        extract_code(code, root, code_dir)
        print(f"  restored  code into {code_dir}")
    if data:
        extract_data(data, data_folder)
        print(f"  restored  data into {data_folder}")
        after_data_restore(data_folder)

    cmd = installer_command(code_dir, args.yes)
    if args.no_install:
        print("\nDone. Run the installer yourself when ready" + (f": {' '.join(cmd)}" if cmd else "."))
        return 0
    if not cmd:
        print(f"\nDone. No installer for this system in {code_dir}, so none was run.")
        return 0
    if not confirm(f"\nRun the installer now ({' '.join(cmd)})?", default=True, assume_yes=args.yes):
        print("Done. Run the installer yourself when ready: " + " ".join(cmd))
        return 0
    print("\nRunning: " + " ".join(cmd), flush=True)
    rc = subprocess.run(cmd, cwd=code_dir).returncode
    print("\nRestore finished." if rc == 0 else f"\nThe installer exited with code {rc}; see above.")
    return rc


def main() -> int:
    p = argparse.ArgumentParser(description=f"Restore {PROJECT} from a backup, then run its installer.")
    p.add_argument("--backup-dir", help="Folder with the backups (default: this script's folder)")
    p.add_argument("--target", help="Folder to restore the code into (default: asks)")
    p.add_argument("--data-dir", help="Folder to restore the data into (default: asks)")
    p.add_argument("--code", help="Code backup file to restore, or 'none' (default: asks)")
    p.add_argument("--data", help="Data backup file to restore, or 'none' (default: asks)")
    p.add_argument("--list", action="store_true", help="Only list the backups")
    p.add_argument("--yes", action="store_true",
                   help="Don't ask: newest backups, the default folders, then the installer")
    p.add_argument("--no-install", action="store_true", help="Don't run the installer afterwards")
    p.add_argument("--ignore-running", action="store_true", help=argparse.SUPPRESS)  # tests only
    args = p.parse_args()
    try:
        return restore(args)
    except Cancelled as e:
        print(f"\nStopped: {e}. Nothing more was changed.")
        return 1
    except KeyboardInterrupt:
        print("\nCancelled.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
