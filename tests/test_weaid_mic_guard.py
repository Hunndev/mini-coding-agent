import sys
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "integrations" / "weaid"))
import weaid_mic_guard as guard  # noqa: E402


class FakeStream:
    def __init__(self):
        self.started = False

    def start(self):
        self.started = True


def test_open_returns_the_stream_when_it_opens_in_time():
    stream = FakeStream()
    assert guard.open_with_deadline(lambda dev: stream, None, deadline=1) is stream
    assert not stream.started  # the caller starts it, as before


def test_open_errors_propagate_so_the_callers_fallback_still_runs():
    def boom(dev):
        raise OSError("device busy")

    with pytest.raises(OSError, match="device busy"):
        guard.open_with_deadline(boom, 3, deadline=1)


def test_slow_open_times_out_then_the_late_stream_is_started():
    release, late = threading.Event(), threading.Event()
    stream = FakeStream()

    def slow(dev):
        release.wait(5)
        return stream

    started = time.monotonic()
    with pytest.raises(guard.MicUnavailable):
        guard.open_with_deadline(slow, None, deadline=0.2, on_late=lambda s: late.set())
    assert time.monotonic() - started < 2  # the caller was not held up

    release.set()
    assert late.wait(2)
    assert stream.started


def test_exact_zero_audio_is_reported_once():
    guard.reset()
    logged = []
    for _ in range(5):
        guard.observe([0, 0, 0, 0])
    assert guard.is_silent()
    assert guard.check_silence(logged.append, "Jump Desktop Microphone")
    assert "Jump Desktop Microphone" in logged[0] and "Remote Control" in logged[0]
    assert not guard.check_silence(logged.append)  # only once
    assert len(logged) == 1


def test_any_signal_means_not_silent():
    guard.reset()
    guard.observe([0, 0, 0])
    guard.observe([0, 3, 0])  # a real microphone's noise floor
    assert not guard.is_silent()
    assert not guard.check_silence(lambda m: pytest.fail("should not report"))


def test_no_blocks_yet_is_not_reported_as_silence():
    guard.reset()
    assert not guard.is_silent()


def test_late_microphone_is_announced_and_gets_the_silence_check():
    guard.reset()
    logged = []
    timer = guard.announce_late(logged.append, "Some Mic")
    timer.cancel()
    assert logged == [guard.LATE_MESSAGE]
    guard.observe([0, 0])
    assert guard.check_silence(logged.append, "Some Mic")
