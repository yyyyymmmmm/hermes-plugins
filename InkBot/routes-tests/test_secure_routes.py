"""Use an isolated loopback ASGI mount; never contact a configured gateway."""
import asyncio
import base64
import hashlib
import importlib.util
import ipaddress
import logging
import os
import ssl
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

from test_routes import routes


@unittest.skipUnless(all(importlib.util.find_spec(module) for module in ('uvicorn', 'cryptography', 'websockets'))
                     and os.path.isdir('/dev/fd'), 'Requires the Webapp TLS runtime')
class SecureRoutesTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.seen = []
        self.runner = NS(webapp_status={'state': 'serving'})
        self.state = NS(gateway_runner=self.runner, auth_required=True, ui_surface='webapp',
                        bound_host='127.0.0.1', bound_port=9120, listener_public_url=None)
        self.owner = asyncio.create_task(asyncio.Event().wait())
        self.runner.session_api = NS(app=NS(web=NS(app=NS(state=self.state))), task=self.owner,
                                     server=NS(config=NS(loaded_app=self.application)))
        self.enterContext(patch.object(routes, '_runner', return_value=self.runner))
        self.enterContext(patch.dict(os.environ, INKBOT_ROUTES_LAN_TLS='1',
                                     INKBOT_ROUTES_TRUSTED_LAN='', INKBOT_ROUTES_TRUSTED_REMOTE=''))
        self.enterContext(patch.object(routes, '_PRIVATE', (ipaddress.ip_network('127.0.0.0/8'),)))
        self.methods, self.cleanup = {}, []
        routes.register(NS(register_rpc=self.methods.__setitem__, on_unload=self.cleanup.append))
        self.addCleanup(self.owner.cancel)
        self.addAsyncCleanup(self.stop)

    async def stop(self):
        for callback in self.cleanup:
            callback()
        await asyncio.sleep(0.03)

    async def application(self, scope, receive, send):
        self.seen.append((scope['type'], scope['path'], scope['scheme']))
        if scope['type'] == 'websocket':
            if hasattr(self, 'ticket_gate'):
                return await self.ticket_gate(scope, receive, send)
            await receive()
            await send({'type': 'websocket.accept'})
            await send({'type': 'websocket.send', 'text': 'isolated mount'})
            await send({'type': 'websocket.close', 'code': 1000})
        else:
            await send({'type': 'http.response.start', 'status': 401, 'headers': []})
            await send({'type': 'http.response.body', 'body': b'login required'})

    async def secure(self):
        self.assertIn('secure', self.methods, 'Only HTTP hints are available; no protected LAN route')
        return await asyncio.to_thread(self.methods['secure'], {}, session_id=None)

    async def request(self, reply, path='/api/status', extra='', host=None):
        url = urlsplit(reply['lan_url'])
        # The first TLS connection collects only a public leaf. Verify its RPC
        # fingerprint, then make a normal trust- and name-checked connection.
        self.pem = await asyncio.to_thread(ssl.get_server_certificate, (url.hostname, url.port), timeout=2)
        der = ssl.PEM_cert_to_DER_cert(self.pem)
        self.assertEqual(hashlib.sha256(der).digest(), base64.b64decode(reply['lan_cert_sha256']))
        context = ssl.create_default_context(cadata=self.pem)
        reader, writer = await asyncio.open_connection(url.hostname, url.port, ssl=context)
        try:
            writer.write(f'GET {path} HTTP/1.1\r\nHost: {host or url.netloc}\r\n{extra}Connection: close\r\n\r\n'.encode())
            await writer.drain()
            return int((await asyncio.wait_for(reader.readline(), timeout=2)).split()[1])
        finally:
            writer.close()
            await writer.wait_closed()

    @unittest.skipUnless(importlib.util.find_spec('truststore'), 'Requires the gateway TLS runtime')
    async def test_gateway_truststore_does_not_verify_an_absent_client_certificate(self):
        import truststore
        # Model the gateway's client-side TLS injection while building the
        # listener. The caller is a separate device using its own pinned trust.
        with patch.object(ssl, 'SSLContext', truststore.SSLContext):
            route = await self.secure()
            self.assertIs(ssl.SSLContext, truststore.SSLContext)
        self.assertIn('lan_url', route)
        self.assertEqual(await self.request(route), 401)
        self.assertEqual(self.seen, [('http', '/api/status', 'https')])

    async def test_private_listener_preserves_gateway_log_handlers(self):
        access = logging.getLogger('uvicorn.access')
        handler = logging.NullHandler()
        with patch.object(access, 'handlers', [handler]), patch.object(access, 'propagate', True):
            route = await self.secure()
            self.assertIn('lan_url', route)
            self.assertEqual(access.handlers, [handler])
            self.assertTrue(access.propagate)

    async def test_pinned_route_preserves_authentication_and_websocket(self):
        first, second = await asyncio.gather(self.secure(), self.secure())
        self.assertEqual(first, second)
        self.assertEqual(set(first), {'version', 'lan_url', 'lan_cert_sha256'})
        self.assertEqual(first['version'], 2)
        self.assertTrue(first['lan_url'].startswith('https://127.0.0.1:'))
        self.assertEqual(await self.request(first), 401)
        import websockets
        context = ssl.create_default_context(cadata=self.pem)
        async with websockets.connect(first['lan_url'].replace('https:', 'wss:') + '/api/ws',
                                      ssl=context, proxy=None) as socket:
            self.assertEqual(await socket.recv(), 'isolated mount')
        self.assertEqual(self.seen, [('http', '/api/status', 'https'), ('websocket', '/api/ws', 'wss')])
        await self.stop()
        with self.assertRaises(OSError):
            await self.request(first)

    async def test_no_new_login_or_forwarded_identity(self):
        route = await self.secure()
        for args in [dict(host='untrusted.example.com'), dict(extra='X-Forwarded-For: 127.0.0.1\r\n'),
                     dict(extra='Origin: https://untrusted.example.com\r\n'), dict(path='/api/auth/login'),
                     dict(path='/'), dict(path='/api/../auth/login')]:
            self.assertEqual(await self.request(route, **args), 403)
        self.assertFalse(self.seen)
        self.state.auth_required = False
        self.assertEqual(await self.request(route), 403)
        self.assertEqual(await self.secure(), {'version': 2})

    async def test_opt_in_only_and_no_client_supplied_binding(self):
        with patch.dict(os.environ, INKBOT_ROUTES_LAN_TLS=''):
            self.assertEqual(await self.secure(), {'version': 2})
        for params, session in [({'host': 'example.com'}, None), ({}, 'demo')]:
            with self.assertRaises(ValueError):
                await asyncio.to_thread(self.methods['secure'], params, session_id=session)
        self.state.bound_host = '0.0.0.0'
        with patch.object(routes, '_interfaces', return_value=['127.0.0.1', '127.0.0.2']):
            self.assertEqual(await self.secure(), {'version': 2})
        self.owner.cancel()
        await asyncio.sleep(0)
        self.assertEqual(await self.secure(), {'version': 2})

    async def test_profile_setting_allows_reload_without_process_environment(self):
        with patch.dict(os.environ):
            os.environ.pop('INKBOT_ROUTES_LAN_TLS', None)
            settings = {}
            context = NS(register_rpc=self.methods.__setitem__, on_unload=self.cleanup.append,
                         get_config=settings.get)
            for value in (None, False, 1, 'true'):
                settings['lan_tls'] = value
                routes.register(context)
                self.assertEqual(await self.secure(), {'version': 2})
            settings['lan_tls'] = True
            routes.register(context)
            active = await self.secure()
            self.assertIn('lan_url', active)
            self.assertEqual(await self.request(active), 401)
            with patch.dict(os.environ, INKBOT_ROUTES_LAN_TLS='0'):
                self.assertEqual(await self.secure(), {'version': 2})
                self.assertEqual(await self.request(active), 403)
            await self.stop()
            settings['lan_tls'] = False
            routes.register(context)
            self.assertEqual(await self.secure(), {'version': 2})
            with self.assertRaises(OSError):
                await self.request(active)

    @unittest.skipUnless(importlib.util.find_spec('hermes_cli'), 'Requires the Hermes Python environment')
    async def test_gateway_permission_and_single_use_ticket(self):
        from gateway.session_plugin_rpc import call_plugin_rpc
        from hermes_cli.dashboard_auth.ws_tickets import mint_ticket, consume_ticket, TicketInvalid
        from persistence.core.errors import AuthorityRefusal
        connection = NS(authority=NS(retired=False), actor=NS(capabilities=set()))
        ref = NS(session_id=None)
        method = 'plugin.inkbot-routes.secure'
        handler = self.methods['secure']
        with self.assertRaises(AuthorityRefusal):
            await call_plugin_rpc(connection, ref, method, handler, {})
        connection.actor.capabilities.add('session:control')
        route = await call_plugin_rpc(connection, ref, method, handler, {})
        await self.request(route)
        import websockets
        from urllib.parse import parse_qs
        async def gated(scope, receive, send):
            ticket = parse_qs(scope['query_string']).get(b'ticket', [b''])[0].decode()
            try:
                identity = consume_ticket(ticket)
            except TicketInvalid:
                return await send({'type': 'websocket.close', 'code': 1008})
            await receive()
            await send({'type': 'websocket.accept'})
            await send({'type': 'websocket.send', 'text': identity['user_id']})
            await send({'type': 'websocket.close', 'code': 1000})
        ticket = mint_ticket(user_id='example', provider='password', issuer=None)
        old = self.runner.session_api.server.config.loaded_app
        self.runner.session_api.server.config.loaded_app = gated
        # A different mounted application must not inherit an existing pin.
        address = route['lan_url'].replace('https:', 'wss:') + '/api/ws?ticket=' + ticket
        context = ssl.create_default_context(cadata=self.pem)
        with self.assertRaises(websockets.exceptions.InvalidStatus):
            await websockets.connect(address, ssl=context, proxy=None)
        self.runner.session_api.server.config.loaded_app = old
        self.ticket_gate = gated
        async with websockets.connect(address, ssl=context, proxy=None) as ws:
            self.assertEqual(await ws.recv(), 'example')
        with self.assertRaises(websockets.exceptions.InvalidStatus):
            await websockets.connect(address, ssl=context, proxy=None)
