#!/usr/bin/env python3
"""Repro for gnome-speaks#195, second cause: a local Talk() must listen after Wyoming says the question.

Usage: python3 -B tests/repros/talk_wyoming_tts_result.py

Live (katana 2026-12-27 11:48, after #39): a local-route Talk spoke ~3 s through Wyoming, then
speaking -> idle with no listening state, no STT line and reply ''. tts() on the Wyoming route
returns {"ok": True, "engine": "wyoming"} (_play_wyoming) -- no "spoken" key -- and
talk_fullduplex's local branch tested `if not spoken.get("spoken"): return spoken`, so it handed
that dict back as the Talk result and never listened. #38's and #39's repros faked tts() as
{"spoken": True} and could not see it. Checks:

  1. END TO END: the REAL tts() over a fake Wyoming server (wyoming_stream.py's FakeServer, a
     fake player) inside the REAL talk_fullduplex -> the listen runs once, Talk returns its text.
  2. tts() shaped {"ok": True, "engine": "wyoming"} -> listen runs.
  3. tts() shaped {"spoken": True, "chars": N} (the Azure route) -> listen runs (control).
  4. tts() {"error": "x"} -> no listen, Talk carries the error.
  5. tts() {"spoken": False, "cancelled": True} -> no listen, Talk carries cancelled.
  6. tts() {"ok": True, "engine": "wyoming", "cancelled": True} -> no listen.

exit 0 = all pass; 1 = a check failed.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import wyoming_stream as ws  # noqa: E402  (sets the tree path + a private XDG_STATE_HOME)
from wyoming_stream import FakeServer, FakeProc, patch_player, check, fails  # noqa: E402

import state        # noqa: E402
import wyoming      # noqa: E402
import speech_tts   # noqa: E402

REAL_TTS = speech_tts.tts


def pin_local(port):
    state.CONFIG.update({
        "speech_backend": "local", "wyoming_host": "127.0.0.1", "wyoming_tts_port": port,
        "wyoming_tts_voice": "", "save_audio_dir": "", "chime_speak": False, "chime_done": False,
        "chime_hum": False, "live_subtitles": False, "vu_meter": False,
    })
    wyoming._azure_down_until = 0.0
    wyoming._local_down_until = 0.0
    os.environ.pop("SPEECH_FORCE_OFFLINE", None)


def talk(tts_result=None):
    """One local-route Talk. tts_result None = the real tts(); else a fake returning it."""
    heard = []
    speech_tts.stop_hum = lambda: None
    speech_tts._stt_mod.stt = lambda **k: (heard.append(k) or {"text": "heard it"})
    if tts_result is None:
        srv = FakeServer(gap=0.0, n=3)
        pin_local(srv.port)
        patch_player(FakeProc())
        speech_tts.tts = REAL_TTS
    else:
        pin_local(1)
        speech_tts.tts = lambda text, **k: dict(tts_result)
    try:
        r = speech_tts.talk_fullduplex("a short question", seconds=5)
    except Exception as e:  # noqa: BLE001
        r = {"exception": repr(e)}
    return heard, r


def main():
    check(wyoming.skip_azure() or True, "setup")
    heard, r = talk()
    check(len(heard) == 1, f"end to end: the real Wyoming tts() is followed by one listen (listens={len(heard)}, result={r})")
    check(r.get("text") == "heard it", f"end to end: Talk returns the reply (result={r})")

    heard, r = talk({"ok": True, "engine": "wyoming"})
    check(len(heard) == 1 and r.get("text") == "heard it", f"wyoming-shaped tts result -> listen (result={r})")
    heard, r = talk({"spoken": True, "chars": 16})
    check(len(heard) == 1 and r.get("text") == "heard it", f"azure-shaped tts result -> listen (control) (result={r})")
    heard, r = talk({"error": "x"})
    check(heard == [] and r.get("error") == "x", f"tts error -> no listen, error carried (result={r})")
    heard, r = talk({"spoken": False, "cancelled": True})
    check(heard == [] and r.get("cancelled") is True, f"tts cancelled -> no listen, cancelled carried (result={r})")
    heard, r = talk({"ok": True, "engine": "wyoming", "cancelled": True})
    check(heard == [] and r.get("cancelled") is True, f"wyoming ok but cancelled -> no listen (result={r})")


try:
    main()
finally:
    ws.cleanup_scratch()

print("\n%d failure(s)" % len(fails))
sys.exit(1 if fails else 0)
