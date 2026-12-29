"""Read-only route hints and an opt-in TLS entrance to the running Webapp."""

import asyncio
import base64
from datetime import datetime, timedelta, timezone
import ipaddress
import logging
import os
import re
import socket
import ssl
import sys
import threading
import time
from contextlib import ExitStack, contextmanager
from urllib.parse import urlsplit


_PRIVATE = tuple(map(ipaddress.ip_network, ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16')))
_LABEL = re.compile(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?')


def _runner():
    # Never initialize a gateway inside a CLI/plugin worker.
    return getattr(sys.modules.get('gateway.run_api'), '_ACTIVE_RUNNER', None)


def _interfaces():
    try:
        import psutil
        stats = psutil.net_if_stats()
        return [entry.address for name, entries in psutil.net_if_addrs().items()
                if name in stats and stats[name].isup
                for entry in entries if entry.family == socket.AF_INET]
    except (ImportError, OSError, RuntimeError, AttributeError):
        return []


def _lan(host, port):
    if not isinstance(host, str) or type(port) is not int or not 1 <= port <= 65535:
        return None
    candidates = set()
    for value in _interfaces() if host == '0.0.0.0' else [host]:
        try:
            address = ipaddress.IPv4Address(value)
        except ValueError:
            continue
        if any(address in network for network in _PRIVATE):
            candidates.add(address)
    if len(candidates) == 1:
        return f'http://{candidates.pop()}:{port}'
    return None


def _remote(value, *, allow_private=False):
    # Only literal HTTPS origins. Reject ambiguous URL syntax before parsing.
    if not isinstance(value, str) or len(value) > 280 or not re.fullmatch(
            r'https://(?:[A-Za-z0-9.-]+|\[[0-9a-fA-F:]+\])(?::[0-9]{1,5})?/?', value):
        return None
    try:
        url = urlsplit(value)
        host, port = url.hostname, url.port
    except ValueError:
        return None
    if not host or len(host) > 253 or port == 0:
        return None
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        labels = host.split('.')
        if (len(labels) < 2 or not all(_LABEL.fullmatch(label) for label in labels)
                or not labels[-1].isalpha() or labels[-1] in ('localhost', 'local', 'internal')
                or host.endswith('.home.arpa')):
            return None
    else:
        private_lan = allow_private and any(address in subnet for subnet in _PRIVATE)
        if not private_lan and (not address.is_global or address.is_multicast or address.is_reserved):
            return None
        host = f'[{address}]' if address.version == 6 else str(address)
    suffix = '' if port in (None, 443) else f':{port}'
    return f'https://{host}{suffix}'


def _routes(runner):
    result = {'version': 1}
    status = getattr(runner, 'webapp_status', None)
    if not isinstance(status, dict) or status.get('state') != 'serving':
        return result
    # Same live mount used by Hermes webapp-status, not a possibly stale config file.
    try:
        state = runner.session_api.app.web.app.state
        if (state.gateway_runner is not runner or state.ui_surface != 'webapp'
                or state.auth_required is not True):
            return result
        host, port = state.bound_host, state.bound_port
    except AttributeError:
        return result
    if lan := _lan(host, port):
        result['lan_url'] = lan
    if remote := _remote(getattr(state, 'listener_public_url', None)):
        result['remote_url'] = remote
        # Only an explicit operator binding of both TLS origins may authorize a
        # handoff. A detected HTTP listener is never a trusted cookie target.
        authorized = _remote(os.getenv('INKBOT_ROUTES_TRUSTED_REMOTE'))
        local = _remote(os.getenv('INKBOT_ROUTES_TRUSTED_LAN'), allow_private=True)
        if authorized == remote and local and local != remote:
            result.update(lan_url=local, trusted_routes=True)
    return result


def discover(params, *, session_id, **_ignored):
    if params != {} or session_id is not None:
        raise ValueError('Expected an empty object without a session')
    return _routes(_runner())


@contextmanager
def _pem_stream(data):
    # SSLContext requires filenames. No key on disk or in arguments. Some pipes
    # hold only 512 bytes; drain concurrently even for a short P-256 PEM.
    read, write = os.pipe()
    def feed():
        try:
            with os.fdopen(write, 'wb') as out:
                out.write(data)
        except BrokenPipeError:
            pass  # The TLS loader already rejected the input.
    thread = threading.Thread(target=feed, daemon=True)
    thread.start()
    try:
        yield f'/dev/fd/{read}'
    finally:
        os.close(read)
        thread.join(timeout=1)


def _identity(host):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization as ser
    from cryptography.hazmat.primitives.asymmetric import ec
    key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, host)])
    now = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(subject).issuer_name(subject)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(minutes=5)).not_valid_after(now + timedelta(days=30))
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.IPv4Address(host))]), False)
            .add_extension(x509.ExtendedKeyUsage([x509.ExtendedKeyUsageOID.SERVER_AUTH]), False)
            .sign(key, hashes.SHA256()))
    # Hermes installs truststore for *outgoing* requests. Its asyncio wrapper
    # also tries to verify an absent client certificate on incoming sockets.
    # Use the original stdlib class saved by truststore for this listener
    # only. Never unpatch ssl; fail closed on an incompatible wrapper.
    context_type = ssl.SSLContext
    if context_type.__module__.startswith('truststore.'):
        from truststore._ssl_constants import _original_SSLContext
        context_type = _original_SSLContext
    if context_type.__module__ != 'ssl':
        raise RuntimeError('Unsupported TLS server context')
    context = context_type(ssl.PROTOCOL_TLS_SERVER)
    # CPython 3.10+ defaults to TLS 1.2 or newer. The stdlib setter recurses
    # when SSLContext was replaced; reject an older default instead.
    if context.minimum_version < ssl.TLSVersion.TLSv1_2:
        raise RuntimeError('TLS 1.2 or newer required')
    with ExitStack() as stack:
        leaf = stack.enter_context(_pem_stream(cert.public_bytes(ser.Encoding.PEM)))
        private = stack.enter_context(_pem_stream(key.private_bytes(
            ser.Encoding.PEM, ser.PrivateFormat.PKCS8, ser.NoEncryption())))
        context.load_cert_chain(leaf, private)
    return context, base64.b64encode(cert.fingerprint(hashes.SHA256())).decode('ascii')


def _admitted(scope, authority):
    try:
        peer = ipaddress.IPv4Address(scope['client'][0])
    except (KeyError, TypeError, IndexError, ValueError):
        return False
    if not any(peer in subnet for subnet in _PRIVATE):
        return False
    headers = scope['headers']
    if [v for k, v in headers if k == b'host'] != [authority]:
        return False
    if any(k in (b'forwarded', b'via', b'x-real-ip', b'true-client-ip') or
           k.startswith((b'x-forwarded-', b'cf-')) or
           (k == b'origin' and v != b'https://' + authority) for k, v in headers):
        return False
    path = scope['path']
    if '\\' in path or any(part in ('.', '..') for part in path.split('/')):
        return False
    if scope['type'] == 'websocket':
        return scope['scheme'] == 'wss' and path.startswith('/api/') and not path.startswith('/api/auth')
    if scope['type'] != 'http' or scope['scheme'] != 'https':
        return False
    if path.startswith('/api/auth'):
        return path in ('/api/auth/me', '/api/auth/ws-ticket')
    return path.startswith('/api/') or path == '/auth/logout'


class _SecureLAN:
    """One private listener per plugin lifetime, owned by the Webapp event loop."""

    def __init__(self, profile_enabled):
        self.profile_enabled = profile_enabled is True
        self.lock = asyncio.Lock()
        self.closed = False
        self.loop = self.server = self.handle = None

    def _enabled(self):
        override = os.getenv('INKBOT_ROUTES_LAN_TLS')
        return self.profile_enabled if override is None else override == '1'

    def secure(self, params, *, session_id, **_ignored):
        if params != {} or session_id is not None:
            raise ValueError('Expected an empty object without a session')
        empty = {'version': 2}
        if self.closed or not self._enabled():
            return empty
        runner = _runner()
        try:
            handle = runner.session_api
            loop = handle.task.get_loop()
            if handle.task.done() or not loop.is_running() or self.loop not in (None, loop):
                return empty
            # Hermes invokes plugin RPCs off-loop. Never block the listener itself.
            try:
                if asyncio.get_running_loop() is loop:
                    return empty
            except RuntimeError:
                pass
            result = asyncio.run_coroutine_threadsafe(self._ensure(runner, handle), loop)
            try:
                return result.result(timeout=3)
            except TimeoutError:
                result.cancel()
        except (AttributeError, ImportError, OSError, RuntimeError, ValueError):
            pass
        return empty

    async def _ensure(self, runner, handle):
        async with self.lock:
            hints = _routes(runner)
            lan = hints.get('lan_url', '')
            if (self.closed or _runner() is not runner or runner.session_api is not handle
                    or handle.task.done() or not lan.startswith('http://') or hints.get('trusted_routes')):
                self._stop()
                return {'version': 2}
            host = urlsplit(lan).hostname
            if (self.server is None or self.handle is not handle or self.host != host
                    or time.monotonic() >= self.rotate_at):
                self._stop()
                await self._start(handle, host)
            reply = {'version': 2, 'lan_url': self.url, 'lan_cert_sha256': self.digest}
            if 'remote_url' in hints:
                reply['remote_url'] = hints['remote_url']
            return reply

    async def _start(self, handle, host):
        import uvicorn
        mount = handle.server.config.loaded_app
        if not callable(mount):
            raise ValueError('Missing Webapp')
        self.loop = asyncio.get_running_loop()
        context, digest = await asyncio.to_thread(_identity, host)
        if self.closed or handle.task.done():
            raise RuntimeError('Webapp stopped')

        async def guarded(scope, receive, send):
            runner = _runner()
            if (not self.closed and self.server is server and not handle.task.done()
                    and getattr(runner, 'session_api', None) is handle
                    and handle.app.web.app.state.auth_required is True
                    and handle.app.web.app.state.gateway_runner is runner
                    and handle.server.config.loaded_app is mount and self._enabled()
                    and _admitted(scope, authority)):
                return await mount(scope, receive, send)
            if scope['type'] == 'websocket':
                return await send({'type': 'websocket.close', 'code': 1008})
            await send({'type': 'http.response.start', 'status': 403, 'headers': []})
            await send({'type': 'http.response.body', 'body': b''})

        config = uvicorn.Config(guarded, host=host, port=0, lifespan='off', proxy_headers=False,
                                interface='asgi3', log_config=None,
                                timeout_graceful_shutdown=1, server_header=False)
        config.load()
        if config.ws_protocol_class is None:
            raise RuntimeError('WebSocket support required')
        # Config(access_log=False) clears the gateway's own global handlers.
        # Suppress paths and one-use query tickets on this listener only.
        class PrivateHTTP(config.http_protocol_class):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                self.access_log = False

        class PrivateSocket(config.ws_protocol_class):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                self.logger = logging.Logger('inkbot-private-ws')
                self.logger.disabled = True
        config.http_protocol_class = PrivateHTTP
        config.ws_protocol_class = PrivateSocket
        config.ssl = context
        server = uvicorn.Server(config)
        server.lifespan = config.lifespan_class(config)
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            sock.bind((host, 0))
            sock.setblocking(False)
            authority = f'{host}:{sock.getsockname()[1]}'.encode('ascii')
            await server.startup(sockets=[sock])
        except BaseException:
            sock.close()
            raise
        self.server, self.handle, self.host = server, handle, host
        self.url, self.digest = 'https://' + authority.decode('ascii'), digest
        self.rotate_at = time.monotonic() + 29 * 86400
        handle.task.add_done_callback(self._owner_stopped)
        if self.closed or handle.task.done():
            self._stop()
            raise RuntimeError('Webapp stopped')

    def _owner_stopped(self, owner):
        if self.handle is not None and self.handle.task is owner:
            self._stop()

    def _stop(self):
        if self.server is not None:
            server, self.server = self.server, None
            self.handle.task.remove_done_callback(self._owner_stopped)
            self.handle = None
            for listener in server.servers:
                listener.close()
            for connection in list(server.server_state.connections):
                connection.shutdown()

    def close(self):
        self.closed = True
        if self.loop is not None and self.loop.is_running():
            self.loop.call_soon_threadsafe(self._stop)


def register(ctx):
    ctx.register_rpc('discover', discover)
    if callable(getattr(ctx, 'on_unload', None)):
        # Registration runs in the owning profile. Never read ambient settings
        # from a remote request, or block the Webapp loop on configuration I/O.
        read = getattr(ctx, 'get_config', None)
        listener = _SecureLAN(read('lan_tls', False) if callable(read) else False)
        ctx.on_unload(listener.close)
        ctx.register_rpc('secure', listener.secure)
