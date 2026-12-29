import importlib.util
from pathlib import Path
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch


spec = importlib.util.spec_from_file_location(
    'routes', Path(__file__).resolve().parents[1] / 'inkbot-routes' / '__init__.py')
routes = importlib.util.module_from_spec(spec)
spec.loader.exec_module(routes)


class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(routes.os.environ, INKBOT_ROUTES_TRUSTED_LAN='', INKBOT_ROUTES_TRUSTED_REMOTE='')
        env.start()
        self.addCleanup(env.stop)
        self.runner = NS(webapp_status={'state': 'serving'})
        self.state = NS(gateway_runner=self.runner, auth_required=True, ui_surface='webapp',
                        bound_host='192.168.44.23', bound_port=8443,
                        listener_public_url='https://gateway.example.com/')
        self.runner.session_api = NS(app=NS(web=NS(app=NS(state=self.state))))

    def test_explicit_tls_pair(self):
        with patch.dict(routes.os.environ, INKBOT_ROUTES_TRUSTED_LAN='https://lan.example.com/',
                        INKBOT_ROUTES_TRUSTED_REMOTE='https://gateway.example.com'):
            self.assertEqual(routes._routes(self.runner), {
                'version': 1, 'trusted_routes': True, 'lan_url': 'https://lan.example.com',
                'remote_url': 'https://gateway.example.com'})
            self.state.listener_public_url = 'https://changed.example.com'
            self.assertNotIn('trusted_routes', routes._routes(self.runner))

    def test_lan_only_does_not_invent_public_origin(self):
        self.state.listener_public_url = None
        with patch.dict(routes.os.environ, INKBOT_ROUTES_TRUSTED_LAN='https://lan.example.com',
                        INKBOT_ROUTES_TRUSTED_REMOTE='https://gateway.example.com'):
            self.assertEqual(routes._routes(self.runner), {'version': 1, 'lan_url': 'http://192.168.44.23:8443'})

    def test_explicit_private_tls_and_canonical_ports(self):
        self.state.listener_public_url = 'https://Gateway.Example.com:443/'
        with patch.dict(routes.os.environ, INKBOT_ROUTES_TRUSTED_LAN='https://192.168.44.23:8443',
                        INKBOT_ROUTES_TRUSTED_REMOTE='https://gateway.example.com'):
            self.assertEqual(routes._routes(self.runner), {
                'version': 1, 'trusted_routes': True, 'lan_url': 'https://192.168.44.23:8443',
                'remote_url': 'https://gateway.example.com'})
            for bad in ('https://gateway.example.com:443', 'https://127.0.0.1', 'https://169.254.1.1',
                        'https://[::1]', 'https://lan.example.com:0', 'https://0x7f.0.0.1'):
                routes.os.environ['INKBOT_ROUTES_TRUSTED_LAN'] = bad
                self.assertNotIn('trusted_routes', routes._routes(self.runner), bad)

    def test_no_implicit_trust(self):
        with patch.dict(routes.os.environ, INKBOT_ROUTES_TRUSTED_REMOTE='https://gateway.example.com'):
            for value in ('', 'http://lan.example.com', 'https://other@example.com', 'https://gateway.example.com'):
                routes.os.environ['INKBOT_ROUTES_TRUSTED_LAN'] = value
                self.assertNotIn('trusted_routes', routes._routes(self.runner))

    def test_registered_handler(self):
        methods = {}
        routes.register(NS(register_rpc=methods.__setitem__))
        self.assertEqual(list(methods), ['discover'])
        with patch.object(routes, '_runner', return_value=self.runner):
            self.assertEqual(methods['discover']({}, session_id=None, host='other.example.com'), {
                'version': 1, 'lan_url': 'http://192.168.44.23:8443',
                'remote_url': 'https://gateway.example.com'})
            for args in ({'host': 'other.example.com'}, {'session_id': 'demo'}, [], None):
                with self.assertRaises(ValueError):
                    methods['discover'](args, session_id=None)
            with self.assertRaises(ValueError):
                methods['discover']({}, session_id='demo')

    def test_hermes_authority(self):
        import asyncio
        try:
            from hermes_cli.plugins import PluginContext, PluginManager, PluginManifest
        except ModuleNotFoundError as error:
            if error.name == 'hermes_cli':
                self.skipTest('Requires the Hermes Python environment')
            raise
        from gateway.session_plugin_rpc import call_plugin_rpc
        from persistence.core.errors import AuthorityRefusal

        manager = PluginManager()
        routes.register(PluginContext(PluginManifest(name='inkbot-routes'), manager))
        method = 'plugin.inkbot-routes.discover'
        handler = manager._plugin_rpc_methods[method]
        connection = NS(authority=NS(retired=False), actor=NS(capabilities=set()))
        ref = NS(session_id=None)
        with patch.object(routes, '_runner', return_value=self.runner) as lookup:
            with self.assertRaises(AuthorityRefusal):
                asyncio.run(call_plugin_rpc(connection, ref, method, handler, {}))
            lookup.assert_not_called()
            connection.actor.capabilities.add('session:control')
            answer = asyncio.run(call_plugin_rpc(connection, ref, method, handler, {}))
            self.assertEqual(answer['remote_url'], 'https://gateway.example.com')

    def test_no_unverified_listener(self):
        for runner in (None, NS(), NS(webapp_status={'state': 'off'})):
            self.assertEqual(routes._routes(runner), {'version': 1})
        for key, bad in [('auth_required', False), ('gateway_runner', None), ('ui_surface', 'dashboard')]:
            with patch.object(self.state, key, bad):
                self.assertEqual(routes._routes(self.runner), {'version': 1})
        self.runner.webapp_status['state'] = 'unavailable'
        self.assertEqual(routes._routes(self.runner), {'version': 1})

    def test_no_inferred_remote(self):
        for value in (None, '', 'http://example.com', 'https://user@example.com',
                      'https://example.com?x', 'https://example.com/#', 'https://example.com/path',
                      'https://example.com:99999', 'https://example.com:0', 'https://127.1',
                      'https://localhost', 'https://[::1]', 'https://192.168.44.23',
                      'https://gateway.local', 'https://example.com\\@other.example.com',
                      'https://exa\nmple.com', 'https://0x7f000001', 'https://[invalid'):
            self.state.listener_public_url = value
            self.assertEqual(routes._routes(self.runner), {
                'version': 1, 'lan_url': 'http://192.168.44.23:8443'}, value)

    def test_lan_requires_private_bind(self):
        for host in ('127.0.0.1', '::', '169.254.1.2', '100.64.0.2', 'example.com', None):
            self.state.bound_host = host
            self.assertNotIn('lan_url', routes._routes(self.runner))
        self.state.bound_host = '10.1.2.3'
        for port in (True, 0, -1, 65536, '443'):
            self.state.bound_port = port
            self.assertNotIn('lan_url', routes._routes(self.runner))

    def test_wildcard_requires_unique_interface(self):
        self.state.bound_host = '0.0.0.0'
        for ips in ([], ['10.1.2.3', '192.168.44.23'], ['127.0.0.1']):
            with patch.object(routes, '_interfaces', return_value=ips):
                self.assertNotIn('lan_url', routes._routes(self.runner))
        with patch.object(routes, '_interfaces', return_value=['127.0.0.1', '10.1.2.3']):
            self.assertEqual(routes._routes(self.runner)['lan_url'], 'http://10.1.2.3:8443')
