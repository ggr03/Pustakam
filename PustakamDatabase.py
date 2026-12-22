"""
Pustakam (पुस्तकम्) — SQLite storage for notebooks, notes, tags and cloud-sync state.
Every note is also mirrored as a Markdown file in ~/.pustakam/notes.

Revisions: every change to a note gets a new revision, its UTC date and time plus
a random suffix, e.g. 2026-12-22T14:44:55.123Z-9f2c41d0. It is unique even if two
devices save in the same instant. "seq" is a counter that only goes up; devices use
it to ask "what changed since I last synced".

Versions: when the title, text or tags change, the previous state is kept. The last
5 per note stay in the database and as files, sorted into folders:
    ~/.pustakam/versions/<notebook>/<note id>_<title>/<date>_<time>_<suffix>.md   (time with milliseconds)
"""
import datetime
import glob
import json
import os
import secrets
import shutil
import sqlite3
import time

import PustakamLogs as logs
from PustakamCloudBase import sanitize_name
from PustakamConfig import DB_PATH, NOTE_VERSIONS, NOTES_DIR, VERSIONS_DIR, ensure_dirs

_UNSET = object()

SCHEMA = """
CREATE TABLE IF NOT EXISTS folders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    parent_id INTEGER REFERENCES folders(id) ON DELETE CASCADE,
    created_at REAL DEFAULT (strftime('%s','now')),
    updated_at REAL DEFAULT (strftime('%s','now'))
);

CREATE TABLE IF NOT EXISTS notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL DEFAULT 'Untitled',
    content TEXT DEFAULT '',
    folder_id INTEGER REFERENCES folders(id) ON DELETE SET NULL,
    created_at REAL DEFAULT (strftime('%s','now')),
    updated_at REAL DEFAULT (strftime('%s','now')),
    sync_status TEXT DEFAULT 'local',
    remote_path TEXT,
    is_deleted INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS tags (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS note_tags (
    note_id INTEGER REFERENCES notes(id) ON DELETE CASCADE,
    tag_id INTEGER REFERENCES tags(id) ON DELETE CASCADE,
    PRIMARY KEY (note_id, tag_id)
);

CREATE TABLE IF NOT EXISTS sync_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    note_id INTEGER,
    action TEXT,
    timestamp REAL DEFAULT (strftime('%s','now')),
    details TEXT
);

-- Cloud sync: which remote file each note is linked to, per provider.
CREATE TABLE IF NOT EXISTS cloud_note_state (
    provider TEXT NOT NULL,
    note_id INTEGER NOT NULL,
    remote_id TEXT NOT NULL,
    remote_rev TEXT,
    local_sig TEXT,
    ext TEXT DEFAULT '.md',
    last_synced REAL,
    PRIMARY KEY (provider, note_id)
);

-- Cloud sync: which remote folder each notebook is linked to, per provider.
CREATE TABLE IF NOT EXISTS cloud_folder_state (
    provider TEXT NOT NULL,
    folder_id INTEGER NOT NULL,
    remote_id TEXT NOT NULL,
    local_name TEXT,
    remote_name TEXT,
    PRIMARY KEY (provider, folder_id)
);

-- Previous versions of each note (the current one is in "notes").
CREATE TABLE IF NOT EXISTS note_versions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    note_id INTEGER NOT NULL REFERENCES notes(id) ON DELETE CASCADE,
    rev TEXT NOT NULL,
    title TEXT NOT NULL,
    content TEXT NOT NULL DEFAULT '',
    tags TEXT NOT NULL DEFAULT '[]',
    folder TEXT NOT NULL DEFAULT '',
    saved_at REAL NOT NULL,
    source TEXT NOT NULL DEFAULT 'app',
    UNIQUE (note_id, rev)
);

CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);

CREATE VIRTUAL TABLE IF NOT EXISTS notes_fts USING fts5(
    title, content, content=notes, content_rowid=id
);

CREATE TRIGGER IF NOT EXISTS notes_ai AFTER INSERT ON notes BEGIN
    INSERT INTO notes_fts(rowid, title, content) VALUES (new.id, new.title, new.content);
END;

CREATE TRIGGER IF NOT EXISTS notes_ad AFTER DELETE ON notes BEGIN
    INSERT INTO notes_fts(notes_fts, rowid, title, content) VALUES('delete', old.id, old.title, old.content);
END;

CREATE TRIGGER IF NOT EXISTS notes_au AFTER UPDATE ON notes BEGIN
    INSERT INTO notes_fts(notes_fts, rowid, title, content) VALUES('delete', old.id, old.title, old.content);
    INSERT INTO notes_fts(rowid, title, content) VALUES (new.id, new.title, new.content);
END;
"""


def get_conn():
    ensure_dirs()
    conn = sqlite3.connect(DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db():
    conn = get_conn()
    conn.executescript(SCHEMA)
    if not conn.execute("SELECT COUNT(*) FROM folders").fetchone()[0]:
        conn.execute("INSERT INTO folders (name) VALUES (?)", ("Default",))
    _upgrade(conn)
    conn.commit()
    conn.close()


def _upgrade(conn):
    """Adds what 1.2 needs to a database made by an earlier version."""
    have = {r["name"] for r in conn.execute("PRAGMA table_info(notes)")}
    for column, kind in (("uid", "TEXT"), ("rev", "TEXT"), ("seq", "INTEGER DEFAULT 0"), ("source", "TEXT DEFAULT 'app'")):
        if column not in have:
            conn.execute(f"ALTER TABLE notes ADD COLUMN {column} {kind}")
    conn.execute("INSERT OR IGNORE INTO meta (key, value) VALUES ('seq', '0')")
    conn.execute("INSERT OR IGNORE INTO meta (key, value) VALUES ('database_id', ?)", (secrets.token_hex(16),))
    for r in conn.execute("SELECT id, updated_at FROM notes WHERE uid IS NULL OR rev IS NULL ORDER BY id").fetchall():
        conn.execute("UPDATE notes SET uid=?, rev=?, seq=? WHERE id=?",
                     (secrets.token_hex(16), new_rev(r["updated_at"]), _next_seq(conn), r["id"]))
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS notes_uid ON notes(uid)")
    conn.execute("CREATE INDEX IF NOT EXISTS notes_seq ON notes(seq)")


def now():
    return time.time()


# --- Revisions ---
class RevisionConflict(Exception):
    """The note changed since the caller read it."""

    def __init__(self, note):
        super().__init__("The note was changed in the meantime")
        self.note = note


def new_rev(ts=None):
    t = datetime.datetime.fromtimestamp(ts or now(), datetime.timezone.utc)
    return f"{t:%Y-%m-%dT%H:%M:%S}.{t.microsecond // 1000:03d}Z-{secrets.token_hex(4)}"


def _next_seq(conn):
    conn.execute("UPDATE meta SET value = CAST(value AS INTEGER) + 1 WHERE key='seq'")
    return int(conn.execute("SELECT value FROM meta WHERE key='seq'").fetchone()[0])


def get_meta(key):
    conn = get_conn()
    row = conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    conn.close()
    return row["value"] if row else None


def _rows(rows):
    return [dict(r) for r in rows]


# --- Folders (notebooks) ---
def get_folders():
    conn = get_conn()
    rows = conn.execute(
        """SELECT f.*, (SELECT COUNT(*) FROM notes n
                         WHERE n.folder_id = f.id AND n.is_deleted = 0) AS note_count
           FROM folders f ORDER BY f.name COLLATE NOCASE"""
    ).fetchall()
    conn.close()
    return _rows(rows)


def get_folder(fid):
    conn = get_conn()
    row = conn.execute("SELECT * FROM folders WHERE id=?", (fid,)).fetchone()
    conn.close()
    return dict(row) if row else None


def create_folder(name, parent_id=None):
    conn = get_conn()
    cur = conn.execute(
        "INSERT INTO folders (name, parent_id, created_at, updated_at) VALUES (?, ?, ?, ?)",
        (name, parent_id, now(), now()),
    )
    conn.commit()
    fid = cur.lastrowid
    conn.close()
    logs.note("created notebook", fid, name)
    return fid


def _folder_name(fid):
    if fid is None:
        return "Unfiled"
    f = get_folder(fid)
    return f["name"] if f else f"#{fid}"


def rename_folder(fid, name):
    old = _folder_name(fid)
    logs.note("renamed notebook", fid, name, f"(was '{old}')")
    conn = get_conn()
    conn.execute("UPDATE folders SET name=?, updated_at=? WHERE id=?", (name, now(), fid))
    conn.commit()
    conn.close()


def delete_folder(fid):
    """Deletes the notebook; its notes move to 'Unfiled' (they are not deleted)."""
    logs.note("deleted notebook", fid, _folder_name(fid), f"({count_live_notes(fid)} note(s) moved to Unfiled)")
    conn = get_conn()
    conn.execute("BEGIN IMMEDIATE")
    for r in conn.execute("SELECT id FROM notes WHERE folder_id=?", (fid,)).fetchall():
        conn.execute("UPDATE notes SET folder_id=NULL, updated_at=?, rev=?, seq=? WHERE id=?",
                     (now(), new_rev(), _next_seq(conn), r["id"]))
    conn.execute("DELETE FROM folders WHERE id=?", (fid,))
    conn.commit()
    conn.close()


def count_live_notes(fid):
    conn = get_conn()
    n = conn.execute(
        "SELECT COUNT(*) FROM notes WHERE folder_id=? AND is_deleted=0", (fid,)
    ).fetchone()[0]
    conn.close()
    return n


# --- Notes ---
def get_notes(folder_id=None, tag=None):
    conn = get_conn()
    sql = "SELECT n.* FROM notes n"
    where, args = ["n.is_deleted=0"], []
    if tag:
        sql += " JOIN note_tags nt ON nt.note_id = n.id JOIN tags t ON t.id = nt.tag_id"
        where.append("t.name = ?")
        args.append(tag)
    if folder_id == "unfiled":
        where.append("n.folder_id IS NULL")
    elif folder_id:
        where.append("n.folder_id = ?")
        args.append(folder_id)
    sql += " WHERE " + " AND ".join(where) + " ORDER BY n.updated_at DESC"
    rows = conn.execute(sql, args).fetchall()
    conn.close()
    return _rows(rows)


def get_all_notes(include_deleted=False):
    conn = get_conn()
    sql = "SELECT * FROM notes" + ("" if include_deleted else " WHERE is_deleted=0")
    rows = conn.execute(sql).fetchall()
    conn.close()
    return _rows(rows)


def get_note(nid):
    conn = get_conn()
    row = conn.execute("SELECT * FROM notes WHERE id=?", (nid,)).fetchone()
    conn.close()
    return dict(row) if row else None


def _clean_tags(names):
    """Trimmed, without blanks and duplicates, in the given order."""
    return list(dict.fromkeys(t.strip() for t in names if t and t.strip()))


def _tag_names(conn, nid):
    return [r["name"] for r in conn.execute(
        "SELECT t.name FROM tags t JOIN note_tags nt ON t.id = nt.tag_id WHERE nt.note_id=? ORDER BY t.name", (nid,))]


def _store_tags(conn, nid, names):
    conn.execute("DELETE FROM note_tags WHERE note_id=?", (nid,))
    for name in names:
        conn.execute("INSERT OR IGNORE INTO tags (name) VALUES (?)", (name,))
        conn.execute("INSERT OR IGNORE INTO note_tags (note_id, tag_id) SELECT ?, id FROM tags WHERE name=?", (nid, name))


def create_note(title, content="", folder_id=None, tags=(), uid=None):
    """uid: given by a device that created the note offline, so that sending it twice
    cannot create it twice."""
    ts = now()
    conn = get_conn()
    try:
        conn.execute("BEGIN IMMEDIATE")
        cur = conn.execute(
            """INSERT INTO notes (title, content, folder_id, created_at, updated_at, uid, rev, seq, source)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (title, content, folder_id, ts, ts, uid or secrets.token_hex(16), new_rev(ts), _next_seq(conn), logs.source.get()),
        )
        nid = cur.lastrowid
        _store_tags(conn, nid, _clean_tags(tags))
        conn.commit()
    finally:
        conn.close()
    _write_note_file(nid, title, content)
    logs.note("created note", nid, title, f"in '{_folder_name(folder_id)}', {len(content or '')} chars")
    return nid


def update_note(nid, title=None, content=None, folder_id=_UNSET, tags=None, base_rev=None):
    """Saves a change as one step and returns the note's revision, or None if there is
    no such note. folder_id: leave unset to keep, None moves it to 'Unfiled'.
    base_rev: the revision the change was made on; if the note has moved on since,
    nothing is saved and RevisionConflict is raised."""
    conn = get_conn()
    try:
        conn.execute("BEGIN IMMEDIATE")          # nothing can change between reading and writing
        row = conn.execute("SELECT * FROM notes WHERE id=?", (nid,)).fetchone()
        if not row:
            return None
        old = dict(row)
        if base_rev is not None and base_rev != old["rev"]:
            raise RevisionConflict(old)
        old_tags = _tag_names(conn, nid)
        t = title if title is not None else old["title"]
        c = content if content is not None else (old["content"] or "")
        f = old["folder_id"] if folder_id is _UNSET else folder_id
        g = old_tags if tags is None else sorted(_clean_tags(tags))
        edited = t != old["title"] or c != (old["content"] or "") or g != sorted(old_tags)
        if not edited and f == old["folder_id"]:
            return old["rev"]                    # saving without a change is not a new version
        if edited:
            _keep_version(conn, old, old_tags)
            if g != sorted(old_tags):
                _store_tags(conn, nid, g)
        ts = now()
        rev = new_rev(ts)
        conn.execute("UPDATE notes SET title=?, content=?, folder_id=?, updated_at=?, rev=?, seq=?, source=? WHERE id=?",
                     (t, c, f, ts, rev, _next_seq(conn), logs.source.get(), nid))
        conn.commit()
    finally:
        conn.close()                             # rolls back if not committed
    _write_note_file(nid, t, c)
    _write_version_files(nid)
    changes = []
    if t != old["title"]:
        changes.append(f"renamed from '{old['title']}'")
    if f != old["folder_id"]:
        changes.append(f"moved '{_folder_name(old['folder_id'])}' -> '{_folder_name(f)}'")
    if c != (old["content"] or ""):
        changes.append(f"text {len(old['content'] or '')} -> {len(c)} chars")
    if g != sorted(old_tags):
        changes.append(f"tags: {', '.join(g) or '(none)'}")
    logs.note("edited note", nid, t, "; ".join(changes))
    return rev


def delete_note(nid, base_rev=None):
    """Soft delete (kept in the database, removed from lists and cloud)."""
    conn = get_conn()
    try:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM notes WHERE id=?", (nid,)).fetchone()
        if not row or row["is_deleted"]:
            return
        if base_rev is not None and base_rev != row["rev"]:
            raise RevisionConflict(dict(row))
        ts = now()
        conn.execute("UPDATE notes SET is_deleted=1, updated_at=?, rev=?, seq=?, source=? WHERE id=?",
                     (ts, new_rev(ts), _next_seq(conn), logs.source.get(), nid))
        conn.commit()
    finally:
        conn.close()
    logs.note("deleted note", nid, row["title"], "(kept in the database, hidden)")
    _remove_note_file(nid)


# --- Previous versions ---
def _keep_version(conn, note, tags):
    folder = conn.execute("SELECT name FROM folders WHERE id=?", (note["folder_id"],)).fetchone()
    conn.execute(
        """INSERT OR IGNORE INTO note_versions (note_id, rev, title, content, tags, folder, saved_at, source)
           VALUES (?,?,?,?,?,?,?,?)""",
        (note["id"], note["rev"], note["title"], note["content"] or "", json.dumps(tags, ensure_ascii=False),
         folder["name"] if folder else "", note["updated_at"], note["source"] or "app"))
    conn.execute(
        """DELETE FROM note_versions WHERE note_id=? AND id NOT IN
             (SELECT id FROM note_versions WHERE note_id=? ORDER BY id DESC LIMIT ?)""",
        (note["id"], note["id"], NOTE_VERSIONS))


def get_versions(nid):
    """Previous versions, newest first."""
    conn = get_conn()
    rows = conn.execute("SELECT * FROM note_versions WHERE note_id=? ORDER BY id DESC", (nid,)).fetchall()
    conn.close()
    return [dict(r, tags=json.loads(r["tags"])) for r in rows]


def restore_version(nid, version_id):
    """Makes an old version current again; what was current becomes a version itself."""
    v = next((v for v in get_versions(nid) if v["id"] == version_id), None)
    if not v:
        return None
    logs.note("restoring version", nid, v["title"], f"saved {v['rev']}")
    return update_note(nid, title=v["title"], content=v["content"], tags=v["tags"])


def _write_version_files(nid):
    """Mirrors the kept versions into folders. The database is the original, so a
    problem here is logged and never blocks saving a note."""
    try:
        for old in glob.glob(os.path.join(glob.escape(VERSIONS_DIR), "*", f"{nid:06d}_*")):
            shutil.rmtree(old)
            if not os.listdir(os.path.dirname(old)):
                os.rmdir(os.path.dirname(old))
        versions = get_versions(nid)
        if not versions:
            return
        note = get_note(nid)
        folder = os.path.join(VERSIONS_DIR, sanitize_name(_folder_name(note["folder_id"])),
                              f"{nid:06d}_{sanitize_name(note['title'])[:80].strip()}")
        os.makedirs(folder)
        for v in versions:
            saved = datetime.datetime.fromtimestamp(v["saved_at"])
            stamp = f"{saved:%Y-%m-%d_%H-%M-%S}-{saved.microsecond // 1000:03d}"     # sorts by time
            with open(os.path.join(folder, f"{stamp}_{v['rev'][-8:]}.md"), "w", encoding="utf-8") as f:
                f.write(f"# {v['title']}\n\n{v['content']}")
    except OSError as e:
        logs.note("could not write version files", nid, None, f"({type(e).__name__}: {e})")


def _fts_query(q):
    terms = [t for t in q.replace('"', " ").split() if t]
    return " ".join(f'"{t}"*' for t in terms)


def search_notes(query):
    fts = _fts_query(query)
    if not fts:
        return []
    conn = get_conn()
    try:
        rows = conn.execute(
            """SELECT n.* FROM notes n
               JOIN notes_fts f ON n.id = f.rowid
               WHERE notes_fts MATCH ? AND n.is_deleted=0
               ORDER BY rank""",
            (fts,),
        ).fetchall()
    except sqlite3.OperationalError:
        rows = []
    conn.close()
    return _rows(rows)


# --- Tags ---
def get_tags():
    conn = get_conn()
    rows = conn.execute(
        """SELECT t.*, COUNT(n.id) AS note_count FROM tags t
           JOIN note_tags nt ON nt.tag_id = t.id
           JOIN notes n ON n.id = nt.note_id AND n.is_deleted = 0
           GROUP BY t.id ORDER BY t.name COLLATE NOCASE"""
    ).fetchall()
    conn.close()
    return _rows(rows)


def get_note_tags(nid):
    conn = get_conn()
    rows = conn.execute(
        """SELECT t.* FROM tags t JOIN note_tags nt ON t.id = nt.tag_id
           WHERE nt.note_id=? ORDER BY t.name""",
        (nid,),
    ).fetchall()
    conn.close()
    return _rows(rows)


def set_note_tags(nid, tag_names):
    return update_note(nid, tags=tag_names)


# --- Sync log ---
def log_sync(nid, action, details=""):
    level = "error" if action.endswith(":error") else ("warning" if "conflict" in action else "info")
    logs.sync_line(f"{action}{f' note #{nid}' if nid else ''}: {details}", level)
    conn = get_conn()
    conn.execute(
        "INSERT INTO sync_log (note_id, action, timestamp, details) VALUES (?,?,?,?)",
        (nid, action, now(), details),
    )
    conn.commit()
    conn.close()


def get_sync_log(limit=100):
    conn = get_conn()
    rows = conn.execute("SELECT * FROM sync_log ORDER BY timestamp DESC LIMIT ?", (limit,)).fetchall()
    conn.close()
    return _rows(rows)


# --- Cloud sync state ---
def cloud_note_states(provider):
    conn = get_conn()
    rows = conn.execute("SELECT * FROM cloud_note_state WHERE provider=?", (provider,)).fetchall()
    conn.close()
    return {r["note_id"]: dict(r) for r in rows}


def cloud_set_note_state(provider, note_id, remote_id, remote_rev, local_sig, ext):
    conn = get_conn()
    conn.execute(
        """INSERT INTO cloud_note_state (provider, note_id, remote_id, remote_rev, local_sig, ext, last_synced)
           VALUES (?,?,?,?,?,?,?)
           ON CONFLICT(provider, note_id) DO UPDATE SET
             remote_id=excluded.remote_id, remote_rev=excluded.remote_rev,
             local_sig=excluded.local_sig, ext=excluded.ext, last_synced=excluded.last_synced""",
        (provider, note_id, remote_id, remote_rev, local_sig, ext, now()),
    )
    conn.commit()
    conn.close()


def cloud_delete_note_state(provider, note_id):
    conn = get_conn()
    conn.execute("DELETE FROM cloud_note_state WHERE provider=? AND note_id=?", (provider, note_id))
    conn.commit()
    conn.close()


def cloud_folder_states(provider):
    conn = get_conn()
    rows = conn.execute("SELECT * FROM cloud_folder_state WHERE provider=?", (provider,)).fetchall()
    conn.close()
    return {r["folder_id"]: dict(r) for r in rows}


def cloud_set_folder_state(provider, folder_id, remote_id, local_name, remote_name):
    conn = get_conn()
    conn.execute(
        """INSERT INTO cloud_folder_state (provider, folder_id, remote_id, local_name, remote_name)
           VALUES (?,?,?,?,?)
           ON CONFLICT(provider, folder_id) DO UPDATE SET
             remote_id=excluded.remote_id, local_name=excluded.local_name,
             remote_name=excluded.remote_name""",
        (provider, folder_id, remote_id, local_name, remote_name),
    )
    conn.commit()
    conn.close()


def cloud_delete_folder_state(provider, folder_id):
    conn = get_conn()
    conn.execute("DELETE FROM cloud_folder_state WHERE provider=? AND folder_id=?", (provider, folder_id))
    conn.commit()
    conn.close()


def cloud_reset(provider):
    conn = get_conn()
    conn.execute("DELETE FROM cloud_note_state WHERE provider=?", (provider,))
    conn.execute("DELETE FROM cloud_folder_state WHERE provider=?", (provider,))
    conn.commit()
    conn.close()


# --- Notes mirrored as Markdown files on disk ---
def _note_path(nid, title):
    safe = "".join(c for c in title if c.isalnum() or c in " _-").strip()[:80]
    if not safe:
        safe = f"note_{nid}"
    return os.path.join(NOTES_DIR, f"{nid:06d}_{safe}.md")


def _write_note_file(nid, title, content):
    _remove_note_file(nid)  # title may have changed -> old filename
    with open(_note_path(nid, title), "w", encoding="utf-8") as f:
        f.write(f"# {title}\n\n{content or ''}")


def _remove_note_file(nid):
    for p in glob.glob(os.path.join(NOTES_DIR, f"{nid:06d}_*")):
        try:
            os.remove(p)
        except OSError:
            pass
