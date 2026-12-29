"""Isolated Hermes session RPC and synthetic logins, no provider calls or real credentials.

Run in a disposable HOME and HERMES_HOME with the Hermes payload on PYTHONPATH.
"""
import asyncio
import json
import time
import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch

import inkbot_subscriptions as sub
from agent.credential_pool import PooledCredential
from gateway.session_contract import SessionRef
from gateway.session_plugin_rpc import call_plugin_rpc


class Live:
    def __init__(self):
        self.route = 'local-example'
        self.task = None
        self.settling = {}
        self.source = NS(chat_id='chat')
        self.claim_gate = asyncio.Lock()
        self.mutation_lock = asyncio.Lock()


def login(slot, provider='anthropic', **override):
    row = dict(id=slot, label='Private label', source='manual', priority=0,
               auth_type='oauth', access_token='fake-' + slot, base_url='https://example.com')
    return PooledCredential.from_dict(provider, {**row, **override})


class TestSubscriptions(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        # Session RPC normally runs inside the selected profile, even with no secrets.
        from agent.secret_scope import set_secret_scope, reset_secret_scope
        self.addCleanup(reset_secret_scope, set_secret_scope({}))
        self.a, self.b = login('one'), login('two')
        self.entries = [self.a, self.b]
        self.target = sub._identity('anthropic', self.b)
        self.live = Live()
        self.agent = NS(provider='anthropic', model='test', session_id='chat', api_key=self.a.runtime_api_key,
                        _credential_pool=NS(provider='anthropic'), base_url='https://example.com')
        self.swaps = []
        self.agent._swap_credential = self.swap
        self.ref = SessionRef('profile', 'chat')
        self.policy = object()
        self.pending = []
        self.adapter = NS(policies={'chat': self.policy})
        self.owner = NS(profile_id='profile', retiring=False, sessions={'chat': self.live},
                        actor=None, adopted={}, runner=NS(_adapter_for_source=lambda source: self.adapter),
                        _pending_rows=lambda ref: self.pending, agent=lambda ref: self.agent,
                        authorize=self.authorize)
        self.connection = NS(authority=self.owner, actor=object())
        self.hooks, self.methods = {}, {}
        self.assertTrue(sub.install(NS(register_hook=self.hooks.__setitem__, register_rpc=self.methods.__setitem__)))
        self.addCleanup(sub._choices.clear)
        self.start(patch.object(sub, '_authority', lambda: self.owner))
        self.start(patch.object(sub, '_policy', lambda *_: (self.policy, 'anthropic', 'test', None)))
        self.start(patch.object(sub, '_entries', lambda provider: [e for e in self.entries if e.provider == provider]))
        self.start(patch('agent.credential_pool_bound_refresh.refresh_bound_entry', self.bound))
        self.start(patch('agent.account_usage_cache.cached_account_usage', return_value=None))

    def start(self, patcher):
        handle = patcher.start()
        self.addCleanup(patcher.stop)
        return handle

    def authorize(self, actor, ref, role):
        self.assertIs(actor, self.connection.actor)
        self.assertEqual(ref, self.ref)
        self.assertEqual(role, 'session:control')

    def bound(self, pool, row_id, *, allow_post):
        self.assertFalse(allow_post)
        self.assertIs(pool, self.agent._credential_pool)
        return next((e for e in self.entries if e.id == row_id), None)

    def swap(self, entry):
        self.swaps.append(entry.id)
        self.agent.api_key = entry.runtime_api_key
        return True

    async def call(self, verb='current', **params):
        self.owner._loop = asyncio.get_running_loop()
        method = 'subscriptions.' + verb
        return await call_plugin_rpc(self.connection, self.ref, 'plugin.inkbot-bridge.' + method,
                                     self.methods[method], {'session_id': 'chat', **params})

    async def select(self):
        return await self.call('select', provider='anthropic', account_id=self.target)

    def turn(self, sid='chat', parent=''):
        self.owner.adopted['chat'] = (1, self.agent)
        return self.hooks['pre_llm_call'](session_id=sid, parent_session_id=parent)

    async def test_authorized_rpc_select_then_turn_and_read_back(self):
        before = await self.call()
        self.assertEqual(before['account_id'], sub._identity('anthropic', self.a))
        self.assertEqual(before['switchable_ids'], [before['account_id'], self.target])
        self.assertNotIn('fake-', json.dumps(before))
        self.assertNotIn('Private label', json.dumps(before))
        result = await self.select()
        self.assertTrue(result['pending'])
        self.assertEqual(result['account_id'], self.target)
        self.assertEqual((await self.call()), result)
        self.assertFalse(self.swaps)
        self.assertIsNone(self.turn())
        self.assertEqual(self.swaps, ['two'])
        self.assertIsNone(self.turn())
        self.assertEqual(self.swaps, ['two'])
        after = await self.call()
        self.assertEqual(after['account_id'], self.target)
        self.assertFalse(after['pending'])

    async def test_declines_missing_scope_cross_provider_and_other_session(self):
        self.assertEqual(sub.current({})['status'], 'unsupported')
        self.assertEqual(sub.current({'session_id': 'other'}, session_id='chat')['status'], 'unsupported')
        self.assertEqual((await self.call('select', provider='xai-oauth', account_id=self.target))['status'], 'changed')
        self.assertEqual((await self.call('select', provider='anthropic', account_id='two'))['status'], 'unavailable')
        self.assertEqual((await self.call(provider='untrusted'))['status'], 'unsupported')
        self.assertEqual((await self.call(provider='anthropic', api_key='not-accepted'))['status'], 'unsupported')
        self.assertFalse(self.swaps)
        self.assertFalse(sub._choices)

    async def test_no_global_choice_and_no_background_or_child_switch(self):
        self.assertEqual((await self.select())['status'], 'ok')
        self.turn('another')
        self.turn(parent='child')
        self.owner.profile_id = 'other'
        self.turn()
        self.owner.profile_id = 'profile'
        self.owner.sessions['chat'] = Live()
        self.turn()
        self.assertFalse(self.swaps)
        self.assertFalse((await self.call())['pending'])

    async def test_compaction_tracks_owner_agent_not_original_id(self):
        self.assertEqual((await self.select())['status'], 'ok')
        self.agent.session_id = 'compacted'
        self.assertIsNone(self.turn('compacted'))
        self.assertEqual(self.swaps, ['two'])

    async def test_busy_queue_gate_and_stale_mutation(self):
        self.pending.append({})
        self.assertEqual((await self.select())['status'], 'busy')
        self.pending.clear()
        async with self.live.claim_gate:
            self.assertEqual((await self.select())['status'], 'busy')
        async with self.live.mutation_lock:
            self.assertEqual((await self.select())['status'], 'busy')
        self.live.task = asyncio.current_task()
        self.assertEqual((await self.select())['status'], 'busy')
        self.live.task = None
        self.adapter.policies['chat'] = object()
        self.assertEqual((await self.select())['status'], 'changed')
        self.assertFalse(sub._choices)

    async def test_skip_dead_key_foreign_endpoint_and_deduplicate(self):
        self.entries.extend([login('removed', last_status='dead'), login('key', auth_type='api_key'),
                             login('other', base_url='https://other.example.com'), self.b])
        self.assertEqual(len((await self.call())['switchable_ids']), 2)
        self.entries[1] = login('two', last_status='exhausted', last_error_reset_at=time.time() + 7200)
        self.entries.pop()
        self.assertEqual((await self.select())['status'], 'limited')
        self.assertFalse(sub._choices)

    async def test_cross_provider_read_only(self):
        other = login('g', provider='xai-oauth')
        self.entries.append(other)
        result = await self.call(provider='xai-oauth')
        self.assertIsNone(result['account_id'])
        self.assertEqual(result['switchable_ids'], [sub._identity('xai-oauth', other)])
        self.assertFalse(sub._choices)

    async def test_deleted_credential_blocks_wrong_account_and_clears_pick(self):
        await self.select()
        self.entries.pop()
        self.assertEqual(self.turn()['action'], 'block')
        self.assertFalse(self.swaps)
        self.assertFalse(sub._choices)

    async def test_refreshed_token_after_adoption_does_not_reapply_or_block(self):
        self.assertEqual((await self.select())["status"], "ok")
        self.assertIsNone(self.turn())
        self.entries[1] = login("two", access_token="fake-renewed")
        self.agent.api_key = self.entries[1].runtime_api_key
        self.assertIsNone(self.turn())
        self.assertEqual(self.swaps, ["two"])
        self.assertEqual((await self.call())["account_id"], sub._identity("anthropic", self.entries[1]))

    async def test_generation_replaced_during_choice_never_swaps(self):
        await self.select()
        def replace_generation(*args, **kwargs):
            self.owner.adopted.clear()
            return self.b
        with patch("agent.credential_pool_bound_refresh.refresh_bound_entry", replace_generation):
            self.assertEqual(self.turn()["action"], "block")
        self.assertFalse(self.swaps)

    async def test_no_secrets_on_failure(self):
        with patch.object(sub, '_entries', side_effect=RuntimeError('private provider payload')):
            self.assertEqual(await self.select(), sub._reply('unavailable'))


if __name__ == '__main__':
    unittest.main()
