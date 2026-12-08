"""Microphone guard for WeAid (linked into WEBIG.AI as core/weaid_mic_guard.py).

Two failures seen on a Mac with no real microphone (a Mac mini whose only
input is a remote-desktop virtual device):

1. Opening the input stream blocked for minutes, and because the open ran on
   the assistant's event loop, everything else waited with it.
   -> open_with_deadline(): the open runs in a helper thread. If it has not
      returned by the deadline the caller gets MicUnavailable and carries on;
      when the open does return later, the stream is started then, so the
      microphone still comes up without a restart.

2. The stream opened but delivered pure digital silence, and nothing told the
   user why the assistant never heard them.
   -> observe() is called for every captured block; start_watch() reports once
      if every sample so far is exactly zero. A real microphone in a silent
      room still has a noise floor, so exact zeros mean "no audio source".

Standard library only.
"""

import threading

OPEN_DEADLINE_S = 10.0
SILENCE_CHECK_S = 20.0

SILENT_MESSAGE = (
    "SYS: 마이크에서 소리가 전혀 들어오지 않습니다{device}. "
    "이 컴퓨터에 실제 마이크가 없거나, 원격 접속용 가상 마이크만 있는 상태입니다. "
    "해결 방법: ① 'Remote Control' 버튼으로 휴대폰을 연결해 휴대폰 마이크로 말하기 "
    "② USB·블루투스 마이크 연결 ③ 글로 입력하기."
)
SLOW_MESSAGE = (
    "SYS: 마이크가 {seconds:.0f}초 안에 열리지 않아 마이크 없이 시작합니다. "
    "글로 입력하거나 'Remote Control'로 휴대폰 마이크를 쓸 수 있습니다. "
    "마이크 권한 창이 떠 있다면 허용해 주세요. 열리는 대로 자동으로 연결합니다."
)
LATE_MESSAGE = "SYS: 마이크가 연결되었습니다."


class MicUnavailable(RuntimeError):
    """The microphone did not open in time. The assistant should keep running."""


_late_streams = []


def open_with_deadline(open_fn, device, deadline=OPEN_DEADLINE_S, on_late=None):
    """Return open_fn(device), or raise MicUnavailable after `deadline` seconds.

    A stream that arrives after the deadline is started and announced through
    `on_late(stream)`. Errors raised by open_fn within the deadline propagate
    unchanged, so the caller's own fallback (e.g. try the default device) works.
    """
    result = {}
    lock = threading.Lock()

    def worker():
        try:
            stream = open_fn(device)
        except Exception as exc:
            with lock:
                result["error"] = exc
            return
        with lock:
            late = result.get("timed_out", False)
            if not late:
                result["stream"] = stream
        if late:
            _late_streams.append(stream)  # keep it referenced, or it is closed again
            try:
                stream.start()
                if on_late:
                    on_late(stream)
            except Exception as exc:
                print(f"[MicGuard] late microphone failed to start: {exc!r}")

    thread = threading.Thread(target=worker, daemon=True, name="weaid-mic-open")
    thread.start()
    thread.join(deadline)
    with lock:
        if "stream" in result:
            return result["stream"]
        if "error" in result:
            raise result["error"]
        result["timed_out"] = True
    raise MicUnavailable(f"microphone did not open within {deadline:.0f}s")


# ── silence detection ────────────────────────────────────────────────────────
_state = {"blocks": 0, "signal": False, "reported": False}
_state_lock = threading.Lock()


def reset():
    with _state_lock:
        _state.update(blocks=0, signal=False, reported=False)


def observe(block):
    """Called from the audio callback for every captured block. Must be cheap:
    after the first non-zero sample it is a single flag check."""
    if _state["signal"]:
        return
    try:
        has_signal = bool(block.any()) if hasattr(block, "any") else any(block)
    except Exception:
        return
    with _state_lock:
        _state["blocks"] += 1
        if has_signal:
            _state["signal"] = True


def is_silent():
    """True when blocks have arrived and every sample was exactly zero."""
    with _state_lock:
        return _state["blocks"] > 0 and not _state["signal"]


def check_silence(log, device_name=""):
    """Report digital silence once. Returns True if it reported."""
    with _state_lock:
        silent = _state["blocks"] > 0 and not _state["signal"]
        if not silent or _state["reported"]:
            return False
        _state["reported"] = True
    device = f" (입력 장치: {device_name})" if device_name else ""
    message = SILENT_MESSAGE.format(device=device)
    print("[MicGuard]", message)
    try:
        log(message)
    except Exception:
        pass
    return True


def start_watch(log, device_name="", delay=SILENCE_CHECK_S):
    """Check for digital silence once, `delay` seconds after the stream opened."""
    timer = threading.Timer(delay, check_silence, args=(log, device_name))
    timer.daemon = True
    timer.start()
    return timer


def announce_late(log, device_name=""):
    """For open_with_deadline's on_late: say the microphone came up after all,
    and give it the same silence check a microphone opened in time gets."""
    print("[MicGuard]", LATE_MESSAGE)
    try:
        log(LATE_MESSAGE)
    except Exception:
        pass
    return start_watch(log, device_name or default_input_name())


def default_input_name():
    try:
        import sounddevice as sd

        return str(sd.query_devices(kind="input").get("name", ""))
    except Exception:
        return ""
