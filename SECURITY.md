# Security: Pustakam (पुस्तकम्)

## Reporting a problem

Please open an issue on [ggr03/Pustakam](https://github.com/ggr03/Pustakam/issues) titled **"Security"**, describing the
area affected but **without exploit details**; the maintainer will follow up privately.

## Design

* **Local first.** Notes live on your computer; the server is meant for your own machine and home LAN.
* **OS sign-in.** Linux PAM or Windows `LogonUser`. By default only the account running Pustakam can sign in.
  Failed sign-ins are rate-limited (5 per 5 minutes per address). Sessions expire after 12 h, and after inactivity
  (default 15 min), which is enforced on the server.
* **No secrets in the browser.** Cookies are `HttpOnly` and `SameSite=Lax`. OneDrive tokens stay on the server in
  `~/.pustakam/rclone.conf` (chmod 600).
* **HTTPS on the network.** TLS 1.2 or newer, with a certificate from a private CA on your computer. The CA carries critical name
  constraints: it can only vouch for this computer's names and private network addresses. Its key never leaves `~/.pustakam/certs`.
  Plain http from other devices reaches only the setup page. IPv6 connections use a hop limit of 1, so answers never leave the
  local network, even if the computer has a public IPv6 address.
* **Trusted devices.** Knowing the password is not enough: the device shows a 6-digit code that is entered on the server computer or
  on an already trusted device. A wrong code ends the request. A device signs in with an ECDSA P-256 key that is stored encrypted and
  is only usable after the notes were unlocked. Revoking takes effect at once.
* **Offline notes.** AES-256-GCM per note, with a random data key. The data key is wrapped by a key derived from the device's passkey
  (WebAuthn PRF, HKDF-SHA-256) or from a passphrase (PBKDF2-HMAC-SHA-256, 1,000,000 rounds, at least 12 characters). Neither the
  passphrase nor an unwrapped key is stored.

## Protections

| Threat | Protection |
|---|---|
| Cross-site scripting (XSS) | Markdown and math pass through DOMPurify (HTML + MathML + SVG profiles) as a final step; KaTeX `trust:false`; titles, previews, tags and weather text are escaped or set as text; Jinja auto-escaping; no inline scripts |
| Script injection | Content-Security-Policy (`script-src 'self'`, `object-src 'none'`, `frame-ancestors 'none'`, `base-uri 'self'`, `form-action 'self'`). All libraries are served by Pustakam itself |
| Clickjacking | `X-Frame-Options: DENY` and `frame-ancestors 'none'` |
| CSRF | State-changing requests with a foreign `Origin` are refused; API calls require the `X-Pustakam: 1` header (needs a CORS pre-flight, which is never granted); `SameSite=Lax` cookies |
| SQL injection | Parameterised queries everywhere; full-text search terms are quoted |
| Command injection | rclone runs from an argument list (no shell); remote paths are prefixed with the remote name; note titles are sanitised into file names |
| Path traversal | Log viewer only serves files listed in the Logs folder, resolved inside it; note file names are sanitised |
| Log forging | Control characters (CR/LF…) in log messages are neutralised |
| Information leaks | Generic error messages to the browser (details in the logs); OS username not shown to other LAN devices; `Cache-Control: no-store` on API responses |
| Brute force | Sign-in rate limit |

## Scan results (release 1.2, 2026-12-22)

| Tool | Scope | Result |
|---|---|---|
| **pip-audit** | Python requirements | ✅ No known vulnerabilities |
| **npm audit** | Bundled marked, DOMPurify, KaTeX, highlight.js | 1 low: KaTeX [GHSA-238p-pmpm-9mq7](https://github.com/advisories/GHSA-238p-pmpm-9mq7). It needs an existing prototype pollution; the fix is a breaking KaTeX release. KaTeX output also passes through DOMPurify |
| **Bandit** | Python, medium and high | 8 findings reviewed, none exploitable: binding to all interfaces (intended), fixed download addresses, a fixed SQL text, and a backup archive that the user picks |
| Tests in a real browser | Note attacks (12 payloads), offline encryption, device approval and revocation, certificate trust, IPv6 reach | ✅ All passed |
| **Snyk** | | Not run for this release |

Release 1.3 (2026-12-22) adds no libraries. Bandit and the browser tests were repeated with the same result, plus a hostile place name in the weather search.

## Scan results (release 1.0, 2026-11-24)

| Tool | Scope | Result |
|---|---|---|
| **Snyk Open Source** | Python dependencies (14) | ✅ No known vulnerabilities |
| **pip-audit** | Installed Python environment | ✅ No known vulnerabilities |
| **Snyk Code** (SAST) | Python, JavaScript, HTML | 19 → **14** issues; **0 high**. All remaining issues reviewed and accepted (below) |
| **Bandit** | Python | No exploitable issues (binding to all interfaces is intentional for LAN access; others false positives) |
| Manual review + tests | XSS payloads in a real browser, CSRF, traversal, SQL/FTS injection, log injection, idle timeout, error leaks | ✅ All blocked |

### Accepted Snyk Code findings

| Finding | Where | Why it is accepted |
|---|---|---|
| Command Injection (medium ×3) | `PustakamOneDrive.py` | The flagged value is the `PUSTAKAM_RCLONE` environment variable, which only the machine's owner can set. It must point at an existing file named `rclone`/`rclone.exe`, and it runs without a shell from an argument list. |
| Path Traversal (low ×8) | `PustakamConfig.py` | Paths come from `PUSTAKAM_DATA_DIR` (owner-set environment variable) or the home folder; not reachable from the web. |
| Path Traversal (low ×3) | `PustakamGetRclone.py` | Install-time helper; the destination folder is passed by the installer. |

## Not covered

* Notes on the **server** are not encrypted at rest; use full-disk encryption (LUKS, BitLocker) if needed. Copies on trusted devices are encrypted.
* A revoked device that never connects again keeps its encrypted copy. The time limit is enforced by the app, so somebody who can
  already unlock the notes could get around it.
* An unlocked device shows its notes to whoever holds it. It locks itself after the inactivity time from Settings.
* A website cannot prove which device it runs on. Passkeys synced by Google, Apple or Microsoft exist on several devices, which is
  why a further browser with such a passkey needs approval.
* Anyone who can sign in as the OS account can read all notes.
* Installing the CA certificate over plain http could be tampered with on a hostile network: compare the fingerprint, as the setup page asks.
