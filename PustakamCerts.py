"""
Pustakam (पुस्तकम्) — HTTPS certificates: a small private certificate authority
(CA) for this computer, plus a server certificate that renews itself.

Why a CA and not one bare self-signed certificate: browsers refuse offline mode
and passkeys on a certificate they do not trust, even after "proceed anyway".
Each device installs the CA certificate once; the server certificate can then be
rotated as often as needed without touching the devices again.

The CA is limited by critical name constraints to this computer's own names and
to private network addresses, so it cannot vouch for any public website.

Files, in ~/.pustakam/certs (folder chmod 700, private files chmod 600):
    ca.key       CA private key: never leaves this computer
    ca.crt       CA certificate: the file devices install
    server.pem   server key + certificate, replaced in one step on renewal

The server runs CertificateKeeper in the background. This file is also a script:
    python PustakamCerts.py status     show the certificate and renewal dates
    python PustakamCerts.py check      renew only if it is due
    python PustakamCerts.py renew      renew now (a running server picks it up)
"""
import datetime
import ipaddress
import os
import socket
import ssl
import sys
import threading

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

import PustakamLogs as logs
from PustakamConfig import DATA_DIR, IS_WINDOWS, load_config

CERT_DIR = os.path.join(DATA_DIR, "certs")
CA_KEY = os.path.join(CERT_DIR, "ca.key")
CA_CERT = os.path.join(CERT_DIR, "ca.crt")
SERVER_PEM = os.path.join(CERT_DIR, "server.pem")

CA_DAYS = 3650
SERVER_DAYS = 90
RENEW_BEFORE_DAYS = 30
CHECK_SECONDS = 6 * 3600        # how often the keeper looks at the expiry date
RELOAD_SECONDS = 30             # how soon a renewal made by the script is picked up

PRIVATE_NETS = [ipaddress.ip_network(n) for n in
                ("127.0.0.0/8", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "::1/128", "fc00::/7")]

_lock = threading.RLock()


def _utcnow():
    return datetime.datetime.now(datetime.timezone.utc)


# ------------------------------------------------------------------ names
def host_name():
    return socket.gethostname().split(".")[0].lower()


def public_name():
    """The name devices should use: passkeys need a host name, not an IP address."""
    return f"{host_name()}.local"


def dns_names():
    return [public_name(), host_name(), "localhost"]


def lan_addresses():
    """This computer's private address on the network, if it is connected."""
    found = {"127.0.0.1"}
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))      # sends nothing; selects the LAN interface
            found.add(s.getsockname()[0])
    except OSError:
        pass
    return sorted(a for a in found if any(ipaddress.ip_address(a) in n for n in PRIVATE_NETS))


# ------------------------------------------------------------------ files
def _prepare_dir():
    os.makedirs(CERT_DIR, exist_ok=True)
    if not IS_WINDOWS:
        os.chmod(CERT_DIR, 0o700)


def _write(path, data, private):
    """Atomic write; private files are never readable by others, even briefly."""
    tmp = path + ".tmp"
    if os.path.exists(tmp):
        os.remove(tmp)
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0),
                 0o600 if private else 0o644)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def _key_pem(key):
    return key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                             serialization.NoEncryption())


def _load_cert(path):
    with open(path, "rb") as f:
        return x509.load_pem_x509_certificate(f.read())


def _public_bytes(key):
    return key.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)


# ------------------------------------------------------------------ certificate authority
def _create_ca():
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Pustakam"),
        x509.NameAttribute(NameOID.COMMON_NAME, f"Pustakam CA ({host_name()})"),
    ])
    now = _utcnow()
    allowed = [x509.DNSName(n) for n in dns_names()] + [x509.IPAddress(n) for n in PRIVATE_NETS]
    ski = x509.SubjectKeyIdentifier.from_public_key(key.public_key())
    cert = (
        x509.CertificateBuilder()
        .subject_name(name).issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(hours=1))
        .not_valid_after(now + datetime.timedelta(days=CA_DAYS))
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(x509.KeyUsage(
            digital_signature=False, content_commitment=False, key_encipherment=False,
            data_encipherment=False, key_agreement=False, key_cert_sign=True, crl_sign=True,
            encipher_only=False, decipher_only=False), critical=True)
        .add_extension(x509.NameConstraints(permitted_subtrees=allowed, excluded_subtrees=None), critical=True)
        .add_extension(ski, critical=False)
        .sign(key, hashes.SHA256())
    )
    _write(CA_KEY, _key_pem(key), private=True)
    _write(CA_CERT, cert.public_bytes(serialization.Encoding.PEM), private=False)
    logs.connection(f"certificate authority created, valid until {cert.not_valid_after_utc:%Y-%m-%d}")
    return key, cert


def _load_ca():
    """Returns (key, cert), creating the CA only when none exists. A damaged or
    half-missing CA is an error: replacing it silently would break every device."""
    have = (os.path.exists(CA_KEY), os.path.exists(CA_CERT))
    if not any(have):
        return _create_ca()
    if not all(have):
        raise RuntimeError(f"The certificate authority in {CERT_DIR} is incomplete. Restore it from a backup, "
                           "or delete that folder and install the new certificate on every device.")
    with open(CA_KEY, "rb") as f:
        key = serialization.load_pem_private_key(f.read(), password=None)
    cert = _load_cert(CA_CERT)
    if _public_bytes(key.public_key()) != _public_bytes(cert.public_key()):
        raise RuntimeError(f"ca.key and ca.crt in {CERT_DIR} do not belong together.")
    return key, cert


# ------------------------------------------------------------------ server certificate
def _issue_server():
    ca_key, ca_cert = _load_ca()
    key = ec.generate_private_key(ec.SECP256R1())       # new key on every renewal
    now = _utcnow()
    end = min(now + datetime.timedelta(days=SERVER_DAYS), ca_cert.not_valid_after_utc)
    san = [x509.DNSName(n) for n in dns_names()] + \
          [x509.IPAddress(ipaddress.ip_address(a)) for a in lan_addresses()]
    cert = (
        x509.CertificateBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, public_name())]))
        .issuer_name(ca_cert.subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(hours=1))
        .not_valid_after(end)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(x509.KeyUsage(
            digital_signature=True, content_commitment=False, key_encipherment=False,
            data_encipherment=False, key_agreement=False, key_cert_sign=False, crl_sign=False,
            encipher_only=False, decipher_only=False), critical=True)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .add_extension(x509.SubjectAlternativeName(san), critical=False)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
        .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False)
        .sign(ca_key, hashes.SHA256())
    )
    # key and certificate share one file, so a reader can never see a mismatched pair
    _write(SERVER_PEM, _key_pem(key) + cert.public_bytes(serialization.Encoding.PEM), private=True)
    return cert


def _names_in(cert):
    san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    return set(san.get_values_for_type(x509.DNSName)) | {str(a) for a in san.get_values_for_type(x509.IPAddress)}


def renewal_reason():
    """Why the server certificate must be renewed now, or None."""
    if not os.path.exists(SERVER_PEM):
        return "no server certificate yet"
    try:
        cert = _load_cert(SERVER_PEM)
        names = _names_in(cert)
    except (ValueError, x509.ExtensionNotFound):
        return "the server certificate is unreadable"
    if cert.not_valid_after_utc - _utcnow() <= datetime.timedelta(days=RENEW_BEFORE_DAYS):
        return f"it expires on {cert.not_valid_after_utc:%Y-%m-%d}"
    missing = (set(dns_names()) | set(lan_addresses())) - names
    if missing:
        return f"this computer has a new name or address: {', '.join(sorted(missing))}"
    if os.path.exists(CA_CERT):
        try:
            cert.verify_directly_issued_by(_load_cert(CA_CERT))
        except Exception:
            return "it was issued by a different certificate authority"
    return None


def renew(reason="requested by the user"):
    with _lock:
        _prepare_dir()
        cert = _issue_server()
        logs.connection(f"server certificate renewed ({reason}), valid until {cert.not_valid_after_utc:%Y-%m-%d}")
        return cert


def ensure():
    """Create or renew whatever is missing or due. Returns the reason, or None."""
    with _lock:
        _prepare_dir()
        _load_ca()
        reason = renewal_reason()
        if reason:
            renew(reason)
        return reason


# ------------------------------------------------------------------ status for Settings
def status():
    if not (os.path.exists(SERVER_PEM) and os.path.exists(CA_CERT)):
        return {"ready": False}
    cert, ca = _load_cert(SERVER_PEM), _load_cert(CA_CERT)
    end = cert.not_valid_after_utc
    fingerprint = ca.fingerprint(hashes.SHA256()).hex().upper()
    return {
        "ready": True,
        "name": public_name(),
        "names": sorted(_names_in(cert)),
        "issued": cert.not_valid_before_utc.timestamp(),
        "expires": end.timestamp(),
        "days_left": max(0, (end - _utcnow()).days),
        "renews": (end - datetime.timedelta(days=RENEW_BEFORE_DAYS)).timestamp(),
        "serial": f"{cert.serial_number:X}",
        "ca_expires": ca.not_valid_after_utc.timestamp(),
        "ca_fingerprint": ":".join(fingerprint[i:i + 2] for i in range(0, len(fingerprint), 2)),
    }


def ca_der():
    """The CA certificate in the form phones and computers install."""
    return _load_cert(CA_CERT).public_bytes(serialization.Encoding.DER)


# ------------------------------------------------------------------ running server
def server_context():
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(SERVER_PEM)
    return ctx


class CertificateKeeper(threading.Thread):
    """Renews the certificate when due and loads it into the running server.
    New connections use the new certificate at once; no restart is needed."""

    def __init__(self, context):
        super().__init__(name="pustakam-certificates", daemon=True)
        self.context = context
        self._stop = threading.Event()
        self._loaded = self._stamp()

    @staticmethod
    def _stamp():
        try:
            return os.stat(SERVER_PEM).st_mtime_ns
        except OSError:
            return None

    def reload_if_changed(self):
        stamp = self._stamp()
        if stamp and stamp != self._loaded:
            self.context.load_cert_chain(SERVER_PEM)
            self._loaded = stamp
            logs.connection("server certificate reloaded without a restart")
            return True
        return False

    def run(self):
        waited = CHECK_SECONDS
        while not self._stop.is_set():
            try:
                if waited >= CHECK_SECONDS:
                    waited = 0
                    ensure()
                self.reload_if_changed()
            except Exception as e:  # keep serving with the current certificate, and try again
                logs.connection(f"certificate check failed: {type(e).__name__}: {e}", "error")
            self._stop.wait(RELOAD_SECONDS)
            waited += RELOAD_SECONDS

    def stop(self):
        self._stop.set()


# ------------------------------------------------------------------ script
def main(argv):
    command = argv[1] if len(argv) == 2 else ""
    if command not in ("status", "check", "renew"):
        print(__doc__)
        return 2
    load_config()
    if command == "renew":
        ensure()
        renew("requested with PustakamCerts.py")
    elif command == "check":
        print(f"Renewed: {reason}" if (reason := ensure()) else "Nothing to renew.")
    s = status()
    if not s["ready"]:
        print("No certificate yet. It is created when the server starts, or with: PustakamCerts.py check")
        return 1
    port = load_config().get("https_port", 5151)
    day = lambda t: datetime.datetime.fromtimestamp(t).strftime("%Y-%m-%d")
    print(f"Address:         https://{s['name']}:{port}\nValid for:       {', '.join(s['names'])}\n"
          f"Expires:         {day(s['expires'])} ({s['days_left']} days left)\nRenews itself:   {day(s['renews'])}\n"
          f"CA expires:      {day(s['ca_expires'])}\nCA fingerprint:  {s['ca_fingerprint']}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
