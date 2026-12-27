#!/usr/bin/env python3
"""Repro for gnome-speaks#195, the listen half: a local-route Talk must listen through Wyoming.

Usage: python3 -B tests/repros/talk_local_listen.py

Live (katana 2026-12-24 19:07): a local-route Talk() spoke through Wyoming, then the
state went speaking -> idle in the same second with no listening state and reply ''.
stt(mode=None) chose 'streaming' whenever HAS_WS and HAS_VAD; stt_streaming opens an
Azure WebSocket with no wyoming.skip_azure() check, failed twice and returned
{"error": ...} at once, and _local_listen kept only .get("text"), so the error vanished.
Checks, with fake stt_streaming/stt_vad/stt_fixed that record their calls:

  1. skip_azure() True, HAS_WS and HAS_VAD -> stt() calls stt_vad, never stt_streaming.
  2. skip_azure() True, mode="streaming" asked for -> stt_vad (streaming has no Wyoming route).
  3. skip_azure() True, no VAD -> stt_fixed.
  4. skip_azure() False -> stt_streaming still chosen (positive control: the fake CAN see it).
  5. _local_listen with stt returning {"error": "x"} -> the result carries "error": "x".
  6. _local_listen with stt returning {"text": "", "cancelled": True} -> the result carries it.
  7. talk_fullduplex on the local route, stt erroring -> Talk's result carries the error
     (gnome-speaks turns result["error"] into reply "error: ...", not a silent '').

exit 0 = all pass; 1 = a check failed.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
os.environ.setdefault("XDG_STATE_HOME", os.path.join(os.environ.get("TMPDIR", "/var/tmp"), "talk-local-listen-state"))

import wyoming       # noqa: E402
import stt           # noqa: E402
import speech_tts    # noqa: E402

fails = []
REAL_STT = stt.stt


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + (f"  [{detail}]" if detail and not ok else ""))
    if not ok:
        fails.append(name)


def route(skip, mode=None, has_ws=True, has_vad=True):
    """Which recorder stt() picks. Returns the list of recorder names called."""
    called = []
    stt.HAS_WS, stt.HAS_VAD = has_ws, has_vad
    stt.stt_streaming = lambda *a, **k: (called.append("streaming") or {"error": "fake azure ws"})
    stt.stt_vad = lambda *a, **k: (called.append("vad") or {"text": "heard"})
    stt.stt_fixed = lambda *a, **k: (called.append("fixed") or {"text": "heard"})
    stt.stt_whisper = lambda *a, **k: (called.append("whisper") or {"text": "heard"})
    stt.play_processing = lambda: None
    wyoming.skip_azure = lambda: skip
    try:
        REAL_STT(seconds=5, mode=mode)
    except Exception as e:  # noqa: BLE001
        called.append("exception " + repr(e))
    return called


c = route(True)
check("local route: stt() picks vad", c == ["vad"], str(c))
check("local route: stt() never opens the Azure WebSocket", "streaming" not in c, str(c))
c = route(True, mode="streaming")
check("local route: an asked-for streaming goes to vad", c == ["vad"], str(c))
c = route(True, has_vad=False)
check("local route, no VAD: stt() picks fixed", c == ["fixed"], str(c))
c = route(False)
check("azure route (control): stt() still picks streaming", c == ["streaming"], str(c))
c = route(False, mode="vad")
check("azure route (control): an asked-for vad stays vad", c == ["vad"], str(c))

speech_tts._stt_mod.stt = lambda **k: {"error": "x"}
r = speech_tts._local_listen(seconds=5)
check("_local_listen carries an stt error", r.get("error") == "x" and r.get("text") == "" and r.get("spoken") is True, str(r))
speech_tts._stt_mod.stt = lambda **k: {"text": "", "cancelled": True}
r = speech_tts._local_listen(seconds=5)
check("_local_listen carries cancelled", r.get("cancelled") is True and r.get("text") == "", str(r))
speech_tts._stt_mod.stt = lambda **k: {"text": "heard it"}
r = speech_tts._local_listen(seconds=5)
check("_local_listen: a reply stays a reply (control)", r == {"spoken": True, "text": "heard it"}, str(r))

speech_tts.stop_hum = lambda: None
speech_tts.tts = lambda text, **k: {"spoken": True, "text": text}
speech_tts._stt_mod.stt = lambda **k: {"error": "Azure STT unreachable"}
wyoming.skip_azure = lambda: True
r = speech_tts.talk_fullduplex("hello there", seconds=5)
check("local Talk: the reply carries the stt error, not a silent ''", bool(r.get("error")), str(r))

sys.exit(1 if fails else 0)
