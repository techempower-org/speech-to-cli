#!/usr/bin/env python3
"""Repro for the warm-up's Azure calls while Azure is skipped (gnome-speaks nit, Sen 12-29 13:03).

Usage: python3 -B tests/repros/prewarm_skip_azure.py

audio._prewarm_all() runs after every speech cycle (_schedule_warmup). It kept the Azure TTS
connection alive with a HEAD to https://<tts_region>.tts.speech.microsoft.com and refreshed the
Azure STT WebSocket, also with speech_backend=local, where neither is used: the HEAD answered
404 from eastus after every cycle. The prewarm player rate already follows wyoming.skip_azure()
(#20); the two Azure warm-ups now do too. Checks, each with the HTTP session and the STT socket
faked (nothing leaves the host):

  1. speech_backend=local, local up -> no HEAD, no STT socket.
  2. SPEECH_FORCE_OFFLINE=1 -> no HEAD, no STT socket.
  3. Azure primary, Azure on cooldown -> no HEAD, no STT socket.
  4. Azure primary and up (control) -> one HEAD to the TTS region, one STT socket refresh.
  5. speech_backend=local with the LOCAL server on cooldown (Azure is the route now) -> both run.
  6. Every case clears state._warmup_pending (the debounce never sticks).

exit 0 = all pass; 1 = a check failed.
"""
import os
import sys
import time
import types

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import wyoming_stream as ws  # noqa: E402,F401  (sets the tree path + a private XDG_STATE_HOME)
from wyoming_stream import check, fails  # noqa: E402

import state   # noqa: E402
import wyoming  # noqa: E402
import audio   # noqa: E402
import stt     # noqa: E402

heads, sockets = [], []


class FakeSession:
    def head(self, url, timeout=None):
        heads.append(url)


audio.get_http_session = lambda: FakeSession()
audio._prewarm_recorder = lambda: None
audio._prewarm_player = lambda rate: None
stt._get_stt_ws = lambda: (sockets.append(1) or (types.SimpleNamespace(), True))


def run(backend, force=False, azure_down=False, local_down=False):
    heads.clear()
    sockets.clear()
    state.CONFIG.update({"speech_backend": backend, "wyoming_host": "127.0.0.1", "tts_region": "eastus",
                         "region": "eastus"})
    state.HAS_WS = True
    if force:
        os.environ["SPEECH_FORCE_OFFLINE"] = "1"
    else:
        os.environ.pop("SPEECH_FORCE_OFFLINE", None)
    now = time.time()
    wyoming._azure_down_until = now + 60 if azure_down else 0.0
    wyoming._local_down_until = now + 60 if local_down else 0.0
    state._warmup_pending = True
    audio._prewarm_all()
    return list(heads), len(sockets), state._warmup_pending


def main():
    h, s, p = run("local")
    check(h == [] and s == 0, f"local backend: no Azure warm-up (HEADs {h}, STT sockets {s})")
    check(p is False, "local backend: warm-up pending cleared")

    h, s, p = run("azure", force=True)
    check(h == [] and s == 0, f"forced offline: no Azure warm-up (HEADs {h}, STT sockets {s})")
    check(p is False, "forced offline: warm-up pending cleared")

    h, s, p = run("azure", azure_down=True)
    check(h == [] and s == 0, f"Azure on cooldown: no Azure warm-up (HEADs {h}, STT sockets {s})")
    check(p is False, "Azure on cooldown: warm-up pending cleared")

    h, s, p = run("azure")
    check(h == ["https://eastus.tts.speech.microsoft.com"] and s == 1,
          f"Azure primary and up: one HEAD and one STT refresh (HEADs {h}, STT sockets {s})")
    check(p is False, "Azure primary: warm-up pending cleared")

    h, s, p = run("local", local_down=True)
    check(h == ["https://eastus.tts.speech.microsoft.com"] and s == 1,
          f"local on cooldown (Azure is the route): both warm-ups run (HEADs {h}, STT sockets {s})")

    print(f"{len(fails)} failed")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
