#!/usr/bin/env python3
"""Repro for gnome-speaks#195: Talk must not touch Azure TTS when the route is local.

Usage: python3 -B tests/repros/talk_local_route.py

talk_fullduplex() used to build the SSML and POST to Azure unconditionally,
ignoring wyoming.skip_azure() (speech_backend=local, SPEECH_FORCE_OFFLINE, or
Azure on cooldown), so a "local" Talk still hit Azure. Checks, with a fake HTTP
session that records every POST and fake tts()/stt():

  1. skip_azure() True  -> zero Azure POSTs, tts() called once with the text,
     stt() called once, result {"spoken": True, "text": <heard>}.
  2. skip_azure() False -> unchanged: the full-duplex Azure path still POSTs
     (positive control: the fake session CAN see a POST).

exit 0 = all pass; 1 = a check failed.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
os.environ.setdefault("XDG_STATE_HOME", os.path.join(os.environ.get("TMPDIR", "/var/tmp"), "talk-local-route-state"))

import wyoming       # noqa: E402
import speech_tts    # noqa: E402

fails = []


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + (f"  [{detail}]" if detail and not ok else ""))
    if not ok:
        fails.append(name)


class FakeProc:
    class _Pipe:
        def close(self): pass
        def write(self, b): return len(b)
        def flush(self): pass
    stdin = _Pipe()
    stdout = _Pipe()
    def terminate(self): pass
    def wait(self, *a, **k): return 0
    def poll(self): return 0


class Session:
    def __init__(self):
        self.posts = []

    def post(self, url, **kw):
        self.posts.append(url)
        raise RuntimeError("fake azure: stop here")


def run(skip):
    sess = Session()
    calls = {"tts": [], "stt": []}
    speech_tts.get_http_session = lambda: sess
    speech_tts.stop_hum = lambda: None
    speech_tts._start_player = lambda *a, **k: FakeProc()   # so the Azure POST IS reachable
    speech_tts.register_proc = lambda p: None
    speech_tts.unregister_proc = lambda p: None
    speech_tts.send_progress = lambda *a, **k: None
    speech_tts.subprocess.Popen = lambda *a, **k: FakeProc()
    speech_tts._build_rec_cmd = lambda: ["true"]
    speech_tts.has_echo_cancel = lambda: False
    wyoming.skip_azure = lambda: skip
    speech_tts.tts = lambda text, **k: (calls["tts"].append(text) or {"spoken": True, "text": text})
    speech_tts._stt_mod.stt = lambda **k: (calls["stt"].append(k) or {"text": "heard it"})
    try:
        res = speech_tts.talk_fullduplex("hello there", seconds=5)
    except Exception as e:  # noqa: BLE001
        res = {"exception": repr(e)}
    return sess, calls, res


sess, calls, res = run(True)
check("local route: zero Azure POSTs", sess.posts == [], str(sess.posts))
check("local route: tts() called once with the text", calls["tts"] == ["hello there"], str(calls["tts"]))
check("local route: listen called once", len(calls["stt"]) == 1, str(calls["stt"]))
check("local route: result shape", res.get("spoken") is True and res.get("text") == "heard it", str(res))

sess, calls, res = run(False)
check("azure route (control): the fake session saw an Azure POST", sess.posts != [], f"posts={sess.posts} res={res}")
check("azure route (control): tts() not used", calls["tts"] == [], str(calls["tts"]))

sys.exit(1 if fails else 0)
