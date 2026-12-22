"""
Pustakam (पुस्तकम्) — trusted devices.

A device (phone, laptop, computer) becomes trusted in two steps: somebody signs in
on it with the OS password and asks for trust, then the request is approved on the
computer that runs Pustakam, or on a device that is already trusted. Both screens
show the same 6-digit code.

What identifies a device:
  * a passkey in the device's own keystore. Every browser on the device can use it,
    so trust belongs to the device and not to one browser;
  * per browser, a signing key that the browser stores encrypted with the notes. It
    can only be used after the notes were unlocked, so a copied disk cannot sync.

A web page cannot prove which device it runs on. If a passkey is bound to its device,
a further browser there is trusted at once. If the passkey is one that Google, Apple
or Microsoft sync between devices, the further browser has to be approved as well.

Script, for a computer without a screen:
    python PustakamDevices.py list
    python PustakamDevices.py approve <6-digit code>
    python PustakamDevices.py revoke <device id>
"""
import base64
import hmac
import json
import secrets
import sys
import threading
import time

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature

import PustakamCerts as certs
import PustakamDatabase as db
import PustakamLogs as logs
from PustakamConfig import APP_NAME, load_config

KINDS = ("phone", "tablet", "laptop", "computer")
REQUEST_SECONDS = 24 * 3600         # an unapproved request disappears after a day
CHALLENGE_SECONDS = 300
TOKEN_SECONDS = 600
LOGIN_CONTEXT = b"pustakam-device-login\0"

SCHEMA = """
CREATE TABLE IF NOT EXISTS devices (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    kind TEXT NOT NULL,
    platform TEXT NOT NULL DEFAULT '',
    user TEXT NOT NULL,
    status TEXT NOT NULL,                -- pending | trusted | revoked | forgotten
    notebooks TEXT,                      -- JSON list of notebook ids, NULL = all
    created_at REAL NOT NULL,
    approved_at REAL,
    revoked_at REAL
);
CREATE TABLE IF NOT EXISTS device_passkeys (
    credential_id TEXT PRIMARY KEY,
    device_id TEXT NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
    public_key TEXT NOT NULL,
    sign_count INTEGER NOT NULL DEFAULT 0,
    device_bound INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS device_browsers (
    id TEXT PRIMARY KEY,
    device_id TEXT NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    public_key TEXT NOT NULL UNIQUE,
    status TEXT NOT NULL,                -- pending | trusted | revoked
    code TEXT,
    storage TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL,
    last_seen REAL,
    last_ip TEXT,
    last_sync REAL
);
-- Answers already given to a device: if the reply got lost, the same change is not applied twice.
CREATE TABLE IF NOT EXISTS device_ops (
    op_id TEXT PRIMARY KEY,
    browser_id TEXT NOT NULL,
    result TEXT NOT NULL,
    at REAL NOT NULL
);
"""

_lock = threading.Lock()
_challenges = {}                    # id -> (bytes, purpose, expires)
_tokens = {}                        # token -> (browser id, expires)


class DeviceError(Exception):
    def __init__(self, message, status=400, **extra):
        super().__init__(message)
        self.status, self.extra = status, extra


def init():
    conn = db.get_conn()
    conn.executescript(SCHEMA)
    conn.commit()
    conn.close()


def _query(sql, args=(), one=False):
    conn = db.get_conn()
    try:
        rows = [dict(r) for r in conn.execute(sql, args).fetchall()]
    finally:
        conn.close()
    return (rows[0] if rows else None) if one else rows


def _execute(*statements):
    conn = db.get_conn()
    try:
        conn.execute("BEGIN IMMEDIATE")
        for sql, args in statements:
            conn.execute(sql, args)
        conn.commit()
    finally:
        conn.close()


def b64(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def unb64(text):
    try:
        return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
    except (ValueError, TypeError) as e:
        raise DeviceError("Malformed data") from e


def _text(value, limit, fallback=""):
    value = " ".join(str(value or "").split())[:limit]
    return value or fallback


# ------------------------------------------------------------------ one-time challenges
def _new_challenge(purpose):
    now, cid, value = time.time(), secrets.token_urlsafe(16), secrets.token_bytes(32)
    with _lock:
        for k in [k for k, v in _challenges.items() if v[2] < now]:
            del _challenges[k]
        if len(_challenges) >= 1000:
            raise DeviceError("Too many requests. Try again in a few minutes.", 429)
        _challenges[cid] = (value, purpose, now + CHALLENGE_SECONDS)
    return cid, value


def _take_challenge(cid, purpose):
    with _lock:
        value, was_for, expires = _challenges.pop(str(cid), (None, None, 0))
    if was_for != purpose or expires < time.time():
        raise DeviceError("This request has expired. Please try again.")
    return value


# ------------------------------------------------------------------ passkeys (WebAuthn)
def _rp():
    port = int(load_config().get("https_port", 5151))
    return certs.public_name(), f"https://{certs.public_name()}:{port}"


def registration_options(user):
    from webauthn import generate_registration_options, options_to_json
    from webauthn.helpers.structs import (AuthenticatorAttachment, AuthenticatorSelectionCriteria,
                                          ResidentKeyRequirement, UserVerificationRequirement)
    cid, challenge = _new_challenge("register")
    options = generate_registration_options(
        rp_id=_rp()[0], rp_name=APP_NAME, user_name=user, user_id=secrets.token_bytes(32), challenge=challenge,
        authenticator_selection=AuthenticatorSelectionCriteria(
            authenticator_attachment=AuthenticatorAttachment.PLATFORM,     # the device's own keystore
            resident_key=ResidentKeyRequirement.PREFERRED,
            user_verification=UserVerificationRequirement.REQUIRED))       # fingerprint, face or device PIN
    return {"challenge_id": cid, "options": json.loads(options_to_json(options))}


def assertion_options():
    from webauthn import generate_authentication_options, options_to_json
    from webauthn.helpers.structs import PublicKeyCredentialDescriptor, UserVerificationRequirement
    known = _query("SELECT p.credential_id FROM device_passkeys p JOIN devices d ON d.id=p.device_id WHERE d.status='trusted'")
    if not known:
        return None
    cid, challenge = _new_challenge("attach")
    options = generate_authentication_options(
        rp_id=_rp()[0], challenge=challenge, user_verification=UserVerificationRequirement.REQUIRED,
        allow_credentials=[PublicKeyCredentialDescriptor(id=unb64(k["credential_id"])) for k in known])
    return {"challenge_id": cid, "options": json.loads(options_to_json(options))}


def _verify_registration(data):
    from webauthn import verify_registration_response
    rp_id, origin = _rp()
    try:
        v = verify_registration_response(
            credential=data["credential"], expected_challenge=_take_challenge(data.get("challenge_id"), "register"),
            expected_rp_id=rp_id, expected_origin=origin, require_user_verification=True)
    except DeviceError:
        raise
    except Exception as e:
        logs.connection(f"passkey registration refused: {type(e).__name__}: {e}", "warning")
        raise DeviceError("The passkey could not be verified.") from e
    return {"id": b64(v.credential_id), "public_key": b64(v.credential_public_key), "sign_count": v.sign_count,
            "device_bound": v.credential_device_type.value == "single_device"}


def _verify_assertion(data):
    from webauthn import verify_authentication_response
    rp_id, origin = _rp()
    key = _query("""SELECT p.*, d.status FROM device_passkeys p JOIN devices d ON d.id=p.device_id
                    WHERE p.credential_id=?""", (str(data["credential"].get("id")),), one=True)
    challenge = _take_challenge(data.get("challenge_id"), "attach")
    if not key or key["status"] != "trusted":
        raise DeviceError("This passkey does not belong to a trusted device.", 403)
    try:
        v = verify_authentication_response(
            credential=data["credential"], expected_challenge=challenge, expected_rp_id=rp_id, expected_origin=origin,
            credential_public_key=unb64(key["public_key"]), credential_current_sign_count=key["sign_count"],
            require_user_verification=True)
    except Exception as e:
        logs.connection(f"passkey refused: {type(e).__name__}: {e}", "warning")
        raise DeviceError("The passkey could not be verified.", 403) from e
    _execute(("UPDATE device_passkeys SET sign_count=? WHERE credential_id=?", (v.new_sign_count, key["credential_id"])))
    return key


# ------------------------------------------------------------------ asking for trust
def _check_public_key(text):
    try:
        key = serialization.load_der_public_key(unb64(str(text)))
    except ValueError as e:
        raise DeviceError("Malformed key") from e
    if not isinstance(key, ec.EllipticCurvePublicKey) or not isinstance(key.curve, ec.SECP256R1):
        raise DeviceError("Unsupported key")
    return str(text)


def _expire_requests():
    limit = time.time() - REQUEST_SECONDS
    _execute(("DELETE FROM device_browsers WHERE status='pending' AND created_at<?", (limit,)),
             ("DELETE FROM devices WHERE status='pending' AND created_at<?", (limit,)))


def request_trust(user, ip, data):
    """A signed-in browser asks to be trusted. Either as a new device, with a new
    passkey if the device supports one, or as a further browser of a known device."""
    _expire_requests()
    if len(_query("SELECT id FROM device_browsers WHERE status='pending'")) >= 20:
        raise DeviceError("Too many devices are waiting for approval.", 429)
    public_key = _check_public_key(data.get("public_key"))
    browser, now = _text(data.get("browser"), 60, "Browser"), time.time()
    bid, code, statements = secrets.token_hex(16), f"{secrets.randbelow(10 ** 6):06d}", []
    status = "pending"
    if data.get("attach"):
        key = _verify_assertion(data["attach"])
        did = key["device_id"]
        if key["device_bound"]:
            status, code = "trusted", None
    else:
        did = secrets.token_hex(16)
        kind = data.get("kind") if data.get("kind") in KINDS else "computer"
        notebooks = data.get("notebooks")
        if notebooks is not None:
            notebooks = json.dumps(sorted({int(n) for n in notebooks}))
        statements.append(("""INSERT INTO devices (id, name, kind, platform, user, status, notebooks, created_at)
                              VALUES (?,?,?,?,?,'pending',?,?)""",
                           (did, _text(data.get("name"), 60, "New device"), kind, _text(data.get("platform"), 40), user, notebooks, now)))
        if data.get("passkey"):
            k = _verify_registration(data["passkey"])
            statements.append(("INSERT INTO device_passkeys VALUES (?,?,?,?,?)",
                               (k["id"], did, k["public_key"], k["sign_count"], int(k["device_bound"]))))
    statements.append(("""INSERT INTO device_browsers (id, device_id, name, public_key, status, code, storage, created_at, last_ip)
                          VALUES (?,?,?,?,?,?,?,?,?)""",
                       (bid, did, browser, public_key, status, code, _text(data.get("storage"), 80), now, ip)))
    _execute(*statements)
    logs.connection(f"device trust requested by '{user}' from {ip}: {_describe(bid)} ({status})")
    return {"browser_id": bid, "device_id": did, "status": status, "code": code}


def _describe(bid):
    r = _query("""SELECT b.name AS browser, d.name, d.kind FROM device_browsers b JOIN devices d ON d.id=b.device_id
                  WHERE b.id=?""", (bid,), one=True)
    return f"{r['kind']} '{r['name']}', {r['browser']}" if r else bid


# ------------------------------------------------------------------ approving and revoking
def approve(bid, code):
    _expire_requests()
    b = _query("SELECT * FROM device_browsers WHERE id=? AND status='pending'", (bid,), one=True)
    if not b:
        raise DeviceError("This request no longer exists.", 404)
    if not hmac.compare_digest(str(code), b["code"] or ""):
        # a wrong code ends the request, so it cannot be guessed
        refuse(bid)
        raise DeviceError("The code did not match, so the request was refused. Ask again on the device.", 403)
    _execute(("UPDATE device_browsers SET status='trusted', code=NULL WHERE id=?", (bid,)),
             ("UPDATE devices SET status='trusted', approved_at=COALESCE(approved_at, ?) WHERE id=? AND status!='revoked'",
              (time.time(), b["device_id"])))
    logs.connection(f"device approved: {_describe(bid)}")


def refuse(bid):
    b = _query("SELECT * FROM device_browsers WHERE id=? AND status='pending'", (bid,), one=True)
    if not b:
        raise DeviceError("This request no longer exists.", 404)
    logs.connection(f"device refused: {_describe(bid)}", "warning")
    _execute(("DELETE FROM device_browsers WHERE id=?", (bid,)),
             ("DELETE FROM devices WHERE id=? AND status='pending'", (b["device_id"],)))


def revoke(did):
    """Blocks the device at once. Its notes are erased when it next contacts the server."""
    d = _query("SELECT * FROM devices WHERE id=? AND status='trusted'", (did,), one=True)
    if not d:
        raise DeviceError("There is no such trusted device.", 404)
    _execute(("UPDATE devices SET status='revoked', revoked_at=? WHERE id=?", (time.time(), did)),
             ("UPDATE device_browsers SET status='revoked', code=NULL WHERE device_id=?", (did,)))
    logs.connection(f"device revoked: {d['kind']} '{d['name']}'", "warning")


def forget(did):
    """Removes a revoked device from the list. The record itself stays, so the device
    is still told to erase its notes if it turns up later."""
    if not _query("SELECT id FROM devices WHERE id=? AND status='revoked'", (did,)):
        raise DeviceError("Only a revoked device can be removed from the list.", 409)
    _execute(("UPDATE devices SET status='forgotten' WHERE id=?", (did,)))


def change(did, data):
    d = _query("SELECT * FROM devices WHERE id=? AND status='trusted'", (did,), one=True)
    if not d:
        raise DeviceError("There is no such trusted device.", 404)
    name, notebooks = _text(data.get("name"), 60, d["name"]), d["notebooks"]
    if "notebooks" in data:
        chosen = data["notebooks"]
        notebooks = None if chosen is None else json.dumps(sorted({int(n) for n in chosen}))
    _execute(("UPDATE devices SET name=?, notebooks=? WHERE id=?", (name, notebooks, did)))
    logs.connection(f"device changed: '{name}', offline notebooks: {notebooks or 'all'}")


def list_devices():
    _expire_requests()
    devices = _query("SELECT * FROM devices WHERE status!='forgotten' ORDER BY status='pending' DESC, status='trusted' DESC, created_at DESC")
    browsers = _query("SELECT id, device_id, name, status, code, storage, created_at, last_seen, last_ip, last_sync "
                      "FROM device_browsers ORDER BY created_at")
    passkeys = {k["device_id"]: bool(k["device_bound"]) for k in _query("SELECT * FROM device_passkeys")}
    for d in devices:
        d["notebooks"] = json.loads(d["notebooks"]) if d["notebooks"] else None
        d["passkey"] = {True: "device", False: "synced"}.get(passkeys.get(d["id"]))
        d["browsers"] = [b for b in browsers if b["device_id"] == d["id"]]
        for key in ("last_seen", "last_sync"):
            d[key] = max((b[key] or 0 for b in d["browsers"]), default=0) or None
    return devices


# ------------------------------------------------------------------ signing in as a device
def _browser(bid):
    """The browser and its device, or a DeviceError that tells the client what to do."""
    b = _query("""SELECT b.*, d.name AS device_name, d.status AS device_status, d.notebooks, d.user
                  FROM device_browsers b JOIN devices d ON d.id=b.device_id WHERE b.id=?""", (str(bid),), one=True)
    if not b:
        # Refused, expired, or this database was restored from an older backup. Not a
        # reason to erase anything: the device may hold changes nobody else has.
        raise DeviceError("This server does not know the device. Ask for trust again.", 403, unknown=True)
    if b["status"] == "revoked" or b["device_status"] in ("revoked", "forgotten"):
        raise DeviceError("This device is no longer trusted.", 403, revoked=True)
    if b["status"] == "pending":
        raise DeviceError("Waiting for approval.", 403, pending=True)
    return b


def login_challenge(bid):
    _browser(bid)
    cid, value = _new_challenge(f"login:{bid}")
    return {"challenge_id": cid, "challenge": b64(value)}


def login(bid, cid, signature, ip):
    """The browser proves it holds its key. The token lives in the page's memory only."""
    b = _browser(bid)
    challenge, raw = _take_challenge(cid, f"login:{bid}"), unb64(str(signature))
    if len(raw) != 64:
        raise DeviceError("Malformed signature")
    der = encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big"))
    try:
        serialization.load_der_public_key(unb64(b["public_key"])).verify(
            der, LOGIN_CONTEXT + b["id"].encode() + b"\0" + challenge, ec.ECDSA(hashes.SHA256()))
    except InvalidSignature as e:
        logs.connection(f"device sign-in FAILED from {ip}: {_describe(bid)}", "warning")
        raise DeviceError("The signature is not valid.", 403) from e
    now, token = time.time(), secrets.token_urlsafe(32)
    with _lock:
        for k in [k for k, v in _tokens.items() if v[1] < now]:
            del _tokens[k]
        _tokens[token] = (b["id"], now + TOKEN_SECONDS)
    _execute(("UPDATE device_browsers SET last_seen=?, last_ip=? WHERE id=?", (now, ip, b["id"])))
    return {"token": token, "expires_in": TOKEN_SECONDS, "device": b["device_name"],
            "offline_days": offline_days()}


def from_token(token):
    """The trusted browser behind a token. Checked against the database every time,
    so revoking works at once."""
    with _lock:
        bid, expires = _tokens.get(str(token), (None, 0))
    if not bid or expires < time.time():
        raise DeviceError("Sign in again.", 401)
    return _browser(bid)


def offline_days():
    return max(1, min(365, int(load_config().get("offline_days", 14))))


# ------------------------------------------------------------------ script
def main(argv):
    db.init_db()
    init()
    command, value = (argv + ["", ""])[1:3]
    try:
        if command == "list":
            for d in list_devices():
                print(f"{d['id']}  {d['status']:8} {d['kind']:9} {d['name']}")
                for b in d["browsers"]:
                    print(f"    {b['status']:8} {b['name']}" + (f"  code {b['code']}" if b["code"] else ""))
        elif command == "approve" and value:
            b = _query("SELECT id FROM device_browsers WHERE status='pending' AND code=?", (value,), one=True)
            if not b:
                raise DeviceError("No device is waiting with this code.")
            approve(b["id"], value)
            print("Approved.")
        elif command == "revoke" and value:
            revoke(value)
            print("Revoked.")
        else:
            print(__doc__)
            return 2
    except DeviceError as e:
        print(e)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
