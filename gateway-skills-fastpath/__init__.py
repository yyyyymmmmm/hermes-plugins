"""Bound only the gateway guide thread join; keep upstream request and cache semantics."""
import logging
import os

log = logging.getLogger('gateway-skills-fastpath')


def register(ctx):
    import hermes_cli
    if getattr(hermes_cli, '__version__', '') != '1.0.8' or not callable(getattr(ctx, 'on_unload', None)):
        log.warning('unsupported host, leaving defaults unchanged')
        return
    from tools import gateway_skills as g
    if getattr(g, 'TURN_START_TIMEOUT_SECONDS', None) != 5.0:
        return
    old = g.TURN_START_TIMEOUT_SECONDS
    budget = 0.25

    def restore():
        if getattr(g, 'TURN_START_TIMEOUT_SECONDS', None) is not budget:
            return
        g.TURN_START_TIMEOUT_SECONDS = old
        log.info('restored pid=%d join=%s', os.getpid(), old)

    ctx.on_unload(restore)
    g.TURN_START_TIMEOUT_SECONDS = budget
    log.info('active pid=%d join=%s http=%s', os.getpid(), g.TURN_START_TIMEOUT_SECONDS, g.REQUEST_TIMEOUT_SECONDS)
