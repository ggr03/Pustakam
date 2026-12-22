#!/usr/bin/env python3
"""
Full backup of Pustakam: the code and your notes, as two separate files.
(PustakamBackup.py is the other, automatic one: a rotating zip of your notes
in ~/.pustakam/backups, run daily by the installer's timer.)

    ./PustakamFullBackup.sh                     Linux
    .\\PustakamFullBackup.ps1                   Windows
    python PustakamFullBackup.py [--note "what changed"] [--backup-dir DIR]

Where backups go is set in ~/.pustakam/config.json:
    "release_backup": {"dir": "/path/to/backups"}
The first run asks for the folder and saves it there. PUSTAKAM_RELEASE_BACKUP_DIR
or --backup-dir override it for one run.

Each run writes, named <project>-v<version>-<ISO date>, with relative paths:
    Pustakam-v<version>-<YYYY-MM-DD>.tar.gz    the code, text files only, once per
        version (skipped if that version is already backed up)
    PustakamDB-v<version>-<YYYY-MM-DD>.tar.gz  pustakam.db + notes/ + config.json;
        one per day, replaced only if something changed
    about-this-backup-Pustakam.txt             log of every backup, newest first
    PustakamRestore.py / .sh / .ps1            so a restore can run from the backup folder

The OneDrive token (rclone.conf), sign-in keys and logs are never included.
The database is copied with SQLite's backup API, so Pustakam can keep running.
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


def _read_version() -> str:
    text = (SRC_DIR / VERSION_FILE).read_text(encoding="utf-8")
    m = re.search(r"""^(?:APP_)?VERSION\s*=\s*["']([^"']+)["']""", text, re.M)
    if not m:
        sys.exit(f"Can't find the version in {VERSION_FILE}.")
    return m.group(1)


VERSION = _read_version()

# ===================================================================== engine
# Everything below is the same for every project; only the settings above differ.

RULE = "-" * 70
DB_SIDECARS = (DB_FILE + "-wal", DB_FILE + "-shm")


def _excluded(rel: str) -> bool:
    name = rel.rsplit("/", 1)[-1]
    return any(fnmatch.fnmatch(name, p) or fnmatch.fnmatch(rel, p) for p in CODE_EXCLUDE)


def _is_text(path: Path) -> bool:
    try:
        with open(path, "rb") as f:
            return b"\0" not in f.read(8192)
    except OSError:
        return False


def _fingerprint(db: Path) -> str | None:
    """Hash of the data in a SQLite file, or None if missing/damaged."""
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


def _snapshot(db: Path, dest: Path) -> None:
    """Consistent copy via SQLite's backup API (safe while the app runs)."""
    src = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    dst = sqlite3.connect(dest)
    try:
        with dst:
            src.backup(dst)
    finally:
        src.close()
        dst.close()


def _git_commit() -> str:
    try:
        out = subprocess.run(["git", "-C", str(SRC_DIR), "rev-parse", "--short", "HEAD"],
                             capture_output=True, text=True, timeout=10)
        if out.returncode != 0:
            return ""
        dirty = subprocess.run(["git", "-C", str(SRC_DIR), "status", "--porcelain"],
                               capture_output=True, text=True, timeout=10).stdout.strip()
        return out.stdout.strip() + (" + uncommitted changes" if dirty else "")
    except (OSError, subprocess.SubprocessError):
        return ""


def _write_atomically(target: Path, build) -> None:
    partial = target.with_name(target.name + ".partial")
    try:
        build(partial)
        os.replace(partial, target)
    finally:
        partial.unlink(missing_ok=True)


def resolve_backup_dir(arg: str | None, interactive: bool) -> Path | None:
    d = arg or os.environ.get(BACKUP_DIR_ENV) or get_setting("dir")
    if d:
        return Path(d).expanduser()
    if not interactive:
        return None
    print(f"No backup folder is set yet (it's kept in {settings_location()}).")
    try:
        answer = input("Folder to keep backups in: ").strip().strip('"')
    except EOFError:
        return None
    if not answer:
        return None
    folder = Path(answer).expanduser().resolve()
    save_setting("dir", str(folder))
    print(f"Saved in {settings_location()}")
    return folder


def backup_code(folder: Path, day: str, log_text: str) -> Path | None:
    existing = sorted(folder.glob(f"{PROJECT}-v{VERSION}-*.tar.gz"))
    if existing:
        print(f"Code:      version {VERSION} is already backed up ({existing[-1].name}); skipped.\n"
              f"           Bump the version ({VERSION_FILE}) to back up new code.")
        return None
    target = folder / f"{PROJECT}-v{VERSION}-{day}.tar.gz"
    root = SRC_DIR.name

    def build(path: Path) -> None:
        with tarfile.open(path, "w:gz") as tar:
            tar.add(SRC_DIR, arcname=root, recursive=False)
            for dirpath, dirnames, filenames in os.walk(SRC_DIR):
                rel = Path(dirpath).relative_to(SRC_DIR).as_posix()
                rel = "" if rel == "." else rel + "/"
                dirnames[:] = sorted(d for d in dirnames
                                     if not _excluded(rel + d) and not Path(dirpath, d).is_symlink())
                for d in dirnames:
                    tar.add(Path(dirpath, d), arcname=f"{root}/{rel}{d}", recursive=False)
                for f in sorted(filenames):
                    p = Path(dirpath, f)
                    if _excluded(rel + f) or p.is_symlink() or not p.is_file():
                        continue
                    if TEXT_ONLY and not _is_text(p):
                        continue
                    tar.add(p, arcname=f"{root}/{rel}{f}")
            data = log_text.encode("utf-8")
            info = tarfile.TarInfo(f"{root}/{LOG_NAME}")
            info.size, info.mtime, info.mode = len(data), int(datetime.datetime.now().timestamp()), 0o644
            tar.addfile(info, io.BytesIO(data))

    _write_atomically(target, build)
    print(f"Code:      {target}  ({target.stat().st_size:,} bytes)")
    return target


def _data_files(base: Path) -> list[tuple[Path, str]]:
    """(path, name in archive) for the data items other than the database."""
    out = []
    for item in DATA_ITEMS:
        p = base / item
        if p.is_file() and not p.is_symlink():
            out.append((p, item))
        elif p.is_dir() and not p.is_symlink():
            for dirpath, dirnames, filenames in os.walk(p):
                dirnames.sort()
                for f in sorted(filenames):
                    fp = Path(dirpath, f)
                    if fp.is_file() and not fp.is_symlink():
                        out.append((fp, fp.relative_to(base).as_posix()))
    return out


def _digest(db_fp: str, files: list[tuple[Path, str]]) -> str:
    h = hashlib.sha256(db_fp.encode())
    for path, name in files:
        h.update(name.encode("utf-8", "surrogatepass"))
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
    return h.hexdigest()


def backup_data(folder: Path, day: str) -> Path | None:
    base = data_dir()
    db = base / DB_FILE if base else None
    if db is None or _fingerprint(db) is None:
        print(f"Data:      no readable database at {db}; not backed up.")
        return None
    target = folder / f"{DB_PREFIX}-v{VERSION}-{day}.tar.gz"
    with tempfile.TemporaryDirectory() as tmp:
        snap = Path(tmp) / DB_FILE
        _snapshot(db, snap)
        files = _data_files(base)
        digest = _digest(_fingerprint(snap) or "", files)
        if target.exists():
            try:
                with tarfile.open(target, "r:gz") as old:
                    if old.pax_headers.get("comment") == f"digest={digest}":
                        print(f"Data:      already backed up today, no changes since ({target.name}).")
                        return None
            except (tarfile.TarError, OSError):
                pass

        def build(path: Path) -> None:
            # The digest rides along as an archive comment, so the next run can
            # tell whether anything changed without unpacking the archive.
            with tarfile.open(path, "w:gz", format=tarfile.PAX_FORMAT,
                              pax_headers={"comment": f"digest={digest}"}) as tar:
                tar.add(snap, arcname=DB_FILE)
                for p, name in files:
                    tar.add(p, arcname=name)

        _write_atomically(target, build)
    print(f"Data:      {target}  ({target.stat().st_size:,} bytes)")
    return target


def log_entry(files: list[str], note: str, when: str) -> str:
    commit = _git_commit()
    lines = [RULE, *files, f"Date/time:  {when}",
             f"Version:    {PROJECT} {VERSION}" + (f" · git {commit}" if commit else ""),
             f"Revision:   {note or '(no note given)'}", ""]
    return "\n".join(lines) + "\n"


def updated_log(folder: Path, entry: str) -> str:
    path = folder / LOG_NAME
    old = path.read_text(encoding="utf-8") if path.exists() else ""
    i = old.find(RULE)
    rest = old[i:] if i >= 0 else ""
    return LOG_HEADER + entry + rest


def copy_restore_tools(folder: Path) -> None:
    for name in RESTORE_FILES:
        src = SRC_DIR / name
        if src.exists():
            shutil.copy2(src, folder / name)


def main() -> int:
    p = argparse.ArgumentParser(description=f"Back up {PROJECT}'s code and data.")
    p.add_argument("--backup-dir", help=f"Backup folder for this run (default: {settings_location()})")
    p.add_argument("--note", default=None, help="What changed (goes into the backup log)")
    p.add_argument("--data-only", action="store_true", help="Back up only the data")
    args = p.parse_args()

    interactive = sys.stdin.isatty()
    folder = resolve_backup_dir(args.backup_dir, interactive)
    if folder is None:
        print(f"No backup folder set. Set it in {settings_location()}, or use --backup-dir / {BACKUP_DIR_ENV}.")
        return 2
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        print(f"Can't use backup folder {folder}: {e}  (is the drive mounted?)")
        return 1
    # Remember where the code lives, so a restore on this machine offers it.
    if get_setting("source_dir") != str(SRC_DIR):
        try:
            save_setting("source_dir", str(SRC_DIR))
        except OSError:
            pass

    now = datetime.datetime.now().astimezone()
    day, when = now.date().isoformat(), now.isoformat(timespec="seconds")
    print(f"{PROJECT} {VERSION} -> {folder}")

    code_due = not args.data_only and not any(folder.glob(f"{PROJECT}-v{VERSION}-*.tar.gz"))
    note = args.note
    if note is None and code_due and interactive:
        try:
            note = input("What changed in this version? (one line, Enter to skip): ").strip()
        except EOFError:
            note = ""
    planned = ([f"{PROJECT}-v{VERSION}-{day}.tar.gz"] if code_due else []) + \
              [f"{DB_PREFIX}-v{VERSION}-{day}.tar.gz"]
    made: list[Path] = []
    if code_due:
        code = backup_code(folder, day, updated_log(folder, log_entry(planned, note or "", when)))
        if code:
            made.append(code)
    elif not args.data_only:
        backup_code(folder, day, "")          # prints why it's skipped
    data = backup_data(folder, day)
    if data:
        made.append(data)

    if made:
        entry = log_entry([m.name for m in made], note or "", when)
        (folder / LOG_NAME).write_text(updated_log(folder, entry), encoding="utf-8")
        print(f"Log:       {folder / LOG_NAME}")
    else:
        print("Nothing new to back up.")
    copy_restore_tools(folder)
    return 0


if __name__ == "__main__":
    sys.exit(main())
