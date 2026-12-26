"""Scoped compatibility shim, no changes to the installed app or on-disk shell state."""
import inspect
import os
import sys
import threading


def register(ctx):
    if sys.platform != "darwin":
        return
    from terminal_backends import local_secret_handoff as backend
    original = getattr(backend, "_pipe_with", None)
    if not original or getattr(original, "_mac_pipe_fix", False):
        return
    try:
        source = inspect.getsource(original)
    except (OSError, TypeError):
        return
    if "if len(data) <= 4096:" not in source or "threading.Thread(target=feed" not in source:
        return

    def pipe_with(data):
        if len(data) <= 512 or len(data) > 4096:
            return original(data)
        reader, writer = os.pipe()

        def send():
            try:
                buf = memoryview(data)
                while buf:
                    n = os.write(writer, buf)
                    if not n:
                        break
                    buf = buf[n:]
            except OSError:
                pass  # The child can exit before consuming its input.
            finally:
                os.close(writer)

        try:
            threading.Thread(target=send, name="hermes-pipe-compat", daemon=True).start()
        except BaseException:
            os.close(reader)
            os.close(writer)
            raise
        return reader

    pipe_with._mac_pipe_fix = True
    backend._pipe_with = pipe_with
