"""
Pustakam (पुस्तकम्) — runs the web app on two ports:

    https  (default 5151)  the full app, for every device on the network
    http   (default 5150)  the full app for this computer only (http://localhost);
                           other devices get the setup page that installs the
                           certificate and then leads to the https address

The certificate is created, renewed and reloaded by PustakamCerts.CertificateKeeper,
which runs in the background for as long as the server does.
"""
import os
import socket
import threading

import PustakamCerts as certs
import PustakamLogs as logs

state = {"https": False, "error": None}
keeper = None


HANDSHAKE_SECONDS = 5
WORKERS = 40        # threads are idle almost all the time; the number limits stalled devices


def _listen(host, port):
    """Sockets for the port: IPv4, plus IPv6 when every address is served, because
    <name>.local is announced with both and many phones try IPv6 first.

    IPv6 addresses are often public ones, so the IPv6 socket gets a hop limit of 1:
    its answers cannot pass a router, and only the local network can connect."""
    def bound(family, address):
        s = socket.socket(family, socket.SOCK_STREAM)
        try:
            if os.name == "posix":
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            if family == socket.AF_INET6:
                s.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
                s.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_UNICAST_HOPS, 1)
            s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            s.bind((address, port))
        except OSError:
            s.close()
            raise
        return s

    if ":" in host:
        return [bound(socket.AF_INET6, host)]
    sockets = [bound(socket.AF_INET, host)]
    if host == "0.0.0.0" and socket.has_ipv6:
        try:
            sockets.append(bound(socket.AF_INET6, "::"))
        except OSError as e:                      # IPv6 switched off: IPv4 is enough
            logs.connection(f"port {port} is served over IPv4 only: {e}", "warning")
    return sockets


def _https_server(app, sock, context):
    """cheroot normally does the TLS handshake in the one thread that accepts
    connections, so a single silent device would block everybody. Here the worker
    thread does it, with a short time limit."""
    import ssl

    from cheroot import errors
    from cheroot.server import HTTPConnection
    from cheroot.ssl.builtin import BuiltinSSLAdapter
    from cheroot.wsgi import Server

    class Adapter(BuiltinSSLAdapter):
        def wrap(self, sock):
            try:
                wrapped = self.context.wrap_socket(sock, server_side=True, do_handshake_on_connect=False)
            except OSError as e:                      # already disconnected
                raise errors.FatalSSLAlert(*e.args) from e
            return wrapped, {"wsgi.url_scheme": "https", "HTTPS": "on"}

    class Connection(HTTPConnection):
        handshake_done = False

        def communicate(self):
            if not self.handshake_done:
                try:
                    self.socket.settimeout(HANDSHAKE_SECONDS)
                    self.socket.do_handshake()
                    self.socket.settimeout(self.server.timeout)
                except (ssl.SSLError, OSError):       # untrusted, silent or not speaking TLS
                    return False
                self.handshake_done = True
            return super().communicate()

    server = Server(sock.getsockname()[:2], app, numthreads=WORKERS, server_name="Pustakam",
                    request_queue_size=64, timeout=20)
    server.ConnectionClass = Connection
    server.ssl_adapter = Adapter(certs.SERVER_PEM, certs.SERVER_PEM)
    server.ssl_adapter.context = context              # the keeper reloads this one on renewal
    server.bind = lambda *a, **k: _use(server, sock)
    return server


def _use(server, sock):
    server.socket = sock
    server.bind_addr = sock.getsockname()[:2]
    return sock


def start_https(app, host, port):
    """Starts https in the background. On failure the local http address still works,
    and Settings shows the reason."""
    global keeper
    try:
        certs.ensure()
        context = certs.server_context()
        servers = [_https_server(app, sock, context) for sock in _listen(host, port)]
        for server in servers:
            server.prepare()                  # listens from now on, so errors surface here
    except Exception as e:
        state.update(https=False, error=f"{type(e).__name__}: {e}")
        logs.connection(f"https could not start on port {port}: {state['error']}", "error")
        print(f"HTTPS could not start on port {port}: {state['error']}", flush=True)
        return False
    for server in servers:
        threading.Thread(target=server.serve, name="pustakam-https", daemon=True).start()
    keeper = certs.CertificateKeeper(context)
    keeper.start()
    state.update(https=True, error=None)
    return True


def run(app, host, http_port, https_port):
    from waitress import serve
    start_https(app, host, https_port)
    serve(app, sockets=_listen(host, http_port), threads=8, ident="Pustakam")
