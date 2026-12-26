"""Local opt-in: reuse direct ChatGPT Codex sockets, never change prompt cache scope."""
from functools import wraps
from urllib.parse import urlsplit


def register(ctx):
    import hermes_cli
    from agent import process_bootstrap as boot
    if getattr(hermes_cli, '__version__', '') != '1.0.8':
        return
    prior = getattr(boot, '_keepalive_expiry', None)
    if not callable(prior) or getattr(prior, '_local_codex_reuse', False):
        return

    @wraps(prior)
    def expiry(base_url, proxy):
        original = prior(base_url, proxy)
        if proxy is not None or original != 20.0 or not isinstance(base_url, str):
            return original
        try:
            url = urlsplit(base_url)
            if (url.scheme == 'https' and url.hostname == 'chatgpt.com'
                    and url.port in (None, 443) and url.username is None
                    and url.path.rstrip('/') == '/backend-api/codex'):
                return 30.0
        except ValueError:
            pass
        return original

    expiry._local_codex_reuse = True
    boot._keepalive_expiry = expiry
