"""
Pustakam (पुस्तकम्) — two-way sync between this server and a trusted device, plus the
web addresses that devices and Settings use.

The device sends the changes it made offline, each with the revision it was based on,
and gets back everything that changed here since its last sync.

    unchanged here since       the device's change is saved (the old text becomes a version)
    changed here as well       this server's text stays; the device's text is saved as a
                               separate note "... (conflict <device> <date>)"
    deleted here, edited there the device's text comes back as a new note
    edited here, deleted there the note stays

A device only ever receives the notebooks chosen for it, and cannot change others.
"""
import datetime
import json
import re
import threading
import time
from functools import wraps

from flask import jsonify, request, session

import PustakamDatabase as db
import PustakamDevices as devices
import PustakamLogs as logs
from PustakamConfig import update_config

MAX_CHANGES = 500
_UID = re.compile(r"[0-9a-f]{32}")
_sync_lock = threading.Lock()


# ------------------------------------------------------------------ sync
def _allowed(browser):
    return None if not browser["notebooks"] else set(json.loads(browser["notebooks"]))


def _by_uid(uid):
    conn = db.get_conn()
    row = conn.execute("SELECT * FROM notes WHERE uid=?", (uid,)).fetchone()
    conn.close()
    return dict(row) if row else None


def _notebook_id(name, allowed):
    """The notebook with this name, created if the device invented it offline."""
    name = " ".join(str(name or "").split())[:120]
    match = next((f for f in db.get_folders() if f["name"].lower() == name.lower()), None) if name else None
    if allowed is not None and (not match or match["id"] not in allowed):
        raise devices.DeviceError("This device can only use the notebooks chosen for it.", 403)
    if not name:
        return None
    return match["id"] if match else db.create_folder(name)


def _apply(change, browser, allowed):
    uid = str(change.get("uid"))
    if not _UID.fullmatch(uid):
        raise devices.DeviceError("Malformed note id")
    note = _by_uid(uid)
    if note and allowed is not None and note["folder_id"] not in allowed:
        raise devices.DeviceError("This note is not available on the device.", 403)
    if change.get("deleted"):
        if not note or note["is_deleted"]:
            return {"result": "ok"}
        try:
            db.delete_note(note["id"], base_rev=str(change.get("base_rev")))
            return {"result": "ok"}
        except db.RevisionConflict:
            return {"result": "kept"}
    title = " ".join(str(change.get("title") or "").split())[:300] or "Untitled"
    content, tags = str(change.get("content") or ""), [str(t)[:60] for t in (change.get("tags") or [])[:50]]
    folder = _notebook_id(change.get("folder"), allowed)
    if not note:
        nid = db.create_note(title, content, folder, tags, uid=uid)
        return {"result": "ok", "rev": db.get_note(nid)["rev"]}
    if note["is_deleted"]:
        db.create_note(title, content, folder, tags)
        return {"result": "restored"}
    same = (note["title"], note["content"] or "", note["folder_id"]) == (title, content, folder) and \
        sorted(t["name"] for t in db.get_note_tags(note["id"])) == sorted(set(tags))
    if same:
        return {"result": "ok", "rev": note["rev"]}
    try:
        rev = db.update_note(note["id"], title=title, content=content, folder_id=folder, tags=tags,
                             base_rev=str(change.get("base_rev")))
        return {"result": "ok", "rev": rev}
    except db.RevisionConflict:
        stamp = datetime.datetime.now().strftime("%Y-%m-%d %H%M")
        db.create_note(f"{title} (conflict {browser['device_name']} {stamp})", content, folder, tags)
        logs.sync_line(f"device conflict in '{note['title']}' with '{browser['device_name']}': both kept", "warning")
        return {"result": "conflict"}


def sync(browser, data):
    changes = data.get("changes") or []
    if not isinstance(changes, list) or len(changes) > MAX_CHANGES:
        raise devices.DeviceError(f"At most {MAX_CHANGES} changes at a time.")
    allowed, results = _allowed(browser), {}
    source = logs.source.set(browser["device_name"])
    try:
        with _sync_lock:                       # one device at a time, so repeats are recognised
            for change in changes:
                op = str(change.get("op_id"))
                if not _UID.fullmatch(op):
                    raise devices.DeviceError("Malformed change id")
                done = devices._query("SELECT result FROM device_ops WHERE op_id=? AND browser_id=?",
                                      (op, browser["id"]), one=True)
                if done:
                    results[op] = json.loads(done["result"])
                    continue
                try:
                    results[op] = _apply(change, browser, allowed)
                except devices.DeviceError as e:
                    results[op] = {"result": "refused", "error": str(e)}
                devices._execute(("INSERT INTO device_ops VALUES (?,?,?,?)",
                                  (op, browser["id"], json.dumps(results[op]), time.time())))
            browser = devices._browser(browser["id"])          # its notebooks may just have changed
            unsettled = [str(c.get("uid")) for c in changes if results[str(c["op_id"])]["result"] != "ok"]
            reply = _changes_for(browser, data, _allowed(browser), unsettled)
    finally:
        logs.source.reset(source)
    now = time.time()
    devices._execute(("UPDATE device_browsers SET last_sync=?, last_seen=? WHERE id=?", (now, now, browser["id"])),
                     ("DELETE FROM device_ops WHERE at<?", (now - 90 * 86400,)))
    if changes or reply["notes"]:
        logs.sync_line(f"device '{browser['device_name']}': received {len(changes)}, sent {len(reply['notes'])}")
    return dict(reply, results=results, offline_days=devices.offline_days())


def _changes_for(browser, data, allowed, unsettled=()):
    """Notes changed since the device's cursor. It gets a full copy if it is new, if
    its notebooks were changed, or if this database was replaced or restored."""
    scope = f"{db.get_meta('database_id')}:{browser['notebooks'] or 'all'}"
    conn = db.get_conn()
    try:
        conn.execute("BEGIN")                  # cursor and notes from the same moment
        latest = int(conn.execute("SELECT value FROM meta WHERE key='seq'").fetchone()[0])
        cursor = data.get("cursor")
        full = data.get("scope") != scope or not isinstance(cursor, int) or not 0 <= cursor <= latest
        rows = conn.execute("SELECT * FROM notes WHERE seq>? ORDER BY seq", (0 if full else cursor,)).fetchall()
        have = {r["uid"] for r in rows}
        for uid in unsettled:                  # the device may have skipped these earlier
            row = conn.execute("SELECT * FROM notes WHERE uid=?", (uid,)).fetchone()
            if row and uid not in have:
                rows.append(row)
                have.add(uid)
        folders = {r["id"]: r["name"] for r in conn.execute("SELECT id, name FROM folders ORDER BY name COLLATE NOCASE")}
        notes = []
        for r in rows:
            visible = not r["is_deleted"] and (allowed is None or r["folder_id"] in allowed)
            if not visible:
                if not full:
                    notes.append({"uid": r["uid"], "removed": True})
                continue
            notes.append({"uid": r["uid"], "rev": r["rev"], "title": r["title"], "content": r["content"] or "",
                          "folder": folders.get(r["folder_id"], ""), "tags": db._tag_names(conn, r["id"]),
                          "created_at": r["created_at"], "updated_at": r["updated_at"]})
    finally:
        conn.close()
    return {"scope": scope, "cursor": latest, "full": full, "notes": notes,
            "folders": [n for i, n in folders.items() if allowed is None or i in allowed]}


# ------------------------------------------------------------------ web addresses
def register(app, login_required, is_local):
    def answers(f):
        @wraps(f)
        def wrapper(*args, **kwargs):
            try:
                return jsonify(f(*args, **kwargs) or {"ok": True})
            except devices.DeviceError as e:
                return jsonify(dict(e.extra, error=str(e))), e.status
            except (KeyError, TypeError, ValueError, AttributeError):
                return jsonify({"error": "Malformed request"}), 400
        return wrapper

    def body():
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            raise devices.DeviceError("Malformed request")
        return data

    def may_approve():
        """Only this computer or an already trusted device may let another one in;
        knowing the password is not enough."""
        if is_local():
            return
        try:
            devices.from_token(request.headers.get("X-Pustakam-Device", ""))
        except devices.DeviceError:
            raise devices.DeviceError("Do this on the computer that runs Pustakam, or on a device that is "
                                      "already trusted.", 403) from None

    # --- on the device, signed in with the password
    @app.route("/api/devices/passkey-options", methods=["POST"])
    @login_required
    @answers
    def api_passkey_options():
        return dict(create=devices.registration_options(session["user"]), attach=devices.assertion_options())

    @app.route("/api/devices/request", methods=["POST"])
    @login_required
    @answers
    def api_request_trust():
        if not request.is_secure:
            raise devices.DeviceError("Open Pustakam at its https address first.")
        return devices.request_trust(session["user"], request.remote_addr, body())

    # --- Settings
    @app.route("/api/devices")
    @login_required
    @answers
    def api_devices():
        try:
            may_approve()
            approver = True
        except devices.DeviceError:
            approver = False
        found = devices.list_devices()
        for d in found:
            for b in d["browsers"]:
                b.pop("code")                  # must be read from the device itself
        return {"devices": found, "may_approve": approver, "offline_days": devices.offline_days()}

    @app.route("/api/devices/browsers/<bid>/approve", methods=["POST"])
    @login_required
    @answers
    def api_approve(bid):
        may_approve()
        devices.approve(bid, body().get("code"))

    @app.route("/api/devices/browsers/<bid>/refuse", methods=["POST"])
    @login_required
    @answers
    def api_refuse(bid):
        devices.refuse(bid)

    @app.route("/api/devices/<did>/revoke", methods=["POST"])
    @login_required
    @answers
    def api_revoke(did):
        devices.revoke(did)

    @app.route("/api/devices/<did>", methods=["PUT"])
    @login_required
    @answers
    def api_change_device(did):
        data = body()
        if "notebooks" in data:
            may_approve()                      # this can send more notes to a device
        devices.change(did, data)

    @app.route("/api/devices/<did>", methods=["DELETE"])
    @login_required
    @answers
    def api_forget_device(did):
        devices.forget(did)

    @app.route("/api/devices/offline-days", methods=["POST"])
    @login_required
    @answers
    def api_offline_days():
        may_approve()
        days = max(1, min(365, int(body()["days"])))
        update_config(lambda c: c.__setitem__("offline_days", days))
        return {"offline_days": days}

    # --- the offline app: no password session, the device proves itself with its key
    @app.route("/api/device/challenge", methods=["POST"])
    @answers
    def api_device_challenge():
        return devices.login_challenge(body().get("browser_id"))

    @app.route("/api/device/login", methods=["POST"])
    @answers
    def api_device_login():
        d = body()
        return devices.login(d.get("browser_id"), d.get("challenge_id"), d.get("signature"), request.remote_addr)

    @app.route("/api/device/sync", methods=["POST"])
    @answers
    def api_device_sync():
        browser = devices.from_token(request.headers.get("X-Pustakam-Device", ""))
        return sync(browser, body())
