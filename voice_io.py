"""Voice input/output for the mini coding agent.

Everything here is optional at import time: numpy, sounddevice and
faster-whisper are imported lazily, so the agent (and the tests) still run
on the standard library alone in text mode.

- Endpointer        decides when an utterance starts and ends from frame loudness
- MicrophoneRecorder records one utterance from the default microphone
- WhisperSTT        local speech-to-text with faster-whisper
- *TTS              text-to-speech with the operating system's own voices
- to_speech / split_answer  turn a coding answer into something worth hearing
"""

import base64
import math
import os
import re
import shutil
import subprocess
import sys
import threading
import time

SAMPLE_RATE = 16000
FRAME_MS = 30
FRAME_SAMPLES = SAMPLE_RATE * FRAME_MS // 1000

# Words that help Whisper spell what developers say.
CODING_VOCABULARY = (
    "파이썬, 함수, 클래스, 변수, 테스트, pytest, 리팩터링, 커밋, 브랜치, git, diff, "
    "README.md, main.py, import, return, async, JSON, API, 에러, 예외, 디버깅"
)


##############################
#### Speech text shaping #####
##############################
SAY_PATTERN = re.compile(r"<say>(.*?)</say>", re.S)
CODE_BLOCK_PATTERN = re.compile(r"```.*?(```|$)", re.S)

SPEECH_NOTES = {
    "ko": {"code": "코드는 화면에 표시했어요.", "more": "나머지는 화면을 확인해 주세요.", "link": "링크"},
    "en": {"code": "The code is on screen.", "more": "The rest is on screen.", "link": "link"},
}


def notes_for(language):
    return SPEECH_NOTES.get(language or "en", SPEECH_NOTES["en"])


def split_answer(text):
    """Split a final answer into (spoken summary or None, screen details)."""
    text = str(text or "")
    match = SAY_PATTERN.search(text)
    if not match:
        return None, text.strip()
    spoken = match.group(1).strip()
    details = (text[:match.start()] + text[match.end():]).strip()
    return spoken or None, details


def to_speech(text, language="ko", limit=260):
    """Make text pleasant to hear: no code, markdown or URLs; short."""
    notes = notes_for(language)
    text = str(text or "")
    had_code = bool(CODE_BLOCK_PATTERN.search(text))
    text = CODE_BLOCK_PATTERN.sub(" ", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"https?://\S+", notes["link"], text)
    text = re.sub(r"`([^`]*)`", r"\1", text)
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"^\s*([#>|]+|[-*+]\s|\d+\.\s)", "", text, flags=re.M)
    text = re.sub(r"[*_~|]+", "", text)
    text = re.sub(r"\s+", " ", text).strip()

    if len(text) > limit:
        cut = text[:limit]
        # Prefer ending on a sentence boundary.
        ends = [cut.rfind(mark) for mark in (". ", "? ", "! ", "다. ", "요. ")]
        end = max(ends)
        cut = cut[: end + 1] if end > limit // 3 else cut.rsplit(" ", 1)[0]
        text = cut.strip() + " " + notes["more"]
    if had_code:
        text = (text + " " + notes["code"]).strip()
    return text


def spoken_reply(answer, language="ko"):
    """Return (what to say, what to print) for a final agent answer."""
    spoken, details = split_answer(answer)
    if spoken:
        return to_speech(spoken, language, limit=320), details
    return to_speech(details, language), details


##############################
#### Utterance endpointing ###
##############################
class Endpointer:
    """Frame-by-frame speech start/end detection from loudness (RMS).

    Pure logic so it can be tested without a microphone. Feed one RMS value
    per frame; `state` becomes "speech" once the user talks and "done" after
    enough trailing silence, or "timeout" if nobody spoke in time.
    """

    def __init__(
        self,
        noise_floor=0.005,
        ratio=3.0,
        min_threshold=0.01,
        start_frames=3,
        silence_ms=900,
        max_speech_ms=30000,
        wait_ms=None,
        frame_ms=FRAME_MS,
    ):
        self.threshold = max(min_threshold, noise_floor * ratio)
        self.start_frames = start_frames
        self.silence_frames = max(1, silence_ms // frame_ms)
        self.max_frames = max(1, max_speech_ms // frame_ms)
        self.wait_frames = None if wait_ms is None else max(1, wait_ms // frame_ms)
        self.state = "waiting"
        self.voiced_run = 0
        self.silent_run = 0
        self.frames = 0
        self.speech_frames = 0

    def feed(self, rms):
        self.frames += 1
        loud = rms >= self.threshold
        if self.state == "waiting":
            self.voiced_run = self.voiced_run + 1 if loud else 0
            if self.voiced_run >= self.start_frames:
                self.state = "speech"
                self.speech_frames = self.voiced_run
            elif self.wait_frames is not None and self.frames >= self.wait_frames:
                self.state = "timeout"
        elif self.state == "speech":
            self.speech_frames += 1
            self.silent_run = 0 if loud else self.silent_run + 1
            if self.silent_run >= self.silence_frames or self.speech_frames >= self.max_frames:
                self.state = "done"
        return self.state


def rms_of(samples):
    """Root mean square of a sequence of floats (numpy array or list)."""
    try:
        import numpy as np

        return float(np.sqrt(np.mean(np.square(samples, dtype="float64")))) if len(samples) else 0.0
    except ImportError:
        return math.sqrt(sum(x * x for x in samples) / len(samples)) if len(samples) else 0.0


##############################
#### Microphone ##############
##############################
class VoiceUnavailable(RuntimeError):
    pass


def missing_voice_packages():
    missing = []
    for module, package in (("numpy", "numpy"), ("sounddevice", "sounddevice"), ("faster_whisper", "faster-whisper")):
        try:
            __import__(module)
        except Exception:
            missing.append(package)
    return missing


class MicrophoneRecorder:
    """Records one utterance at a time from the default input device."""

    def __init__(self, silence_ms=900, max_speech_ms=30000, device=None):
        try:
            import numpy  # noqa: F401
            import sounddevice  # noqa: F401
        except Exception as exc:
            raise VoiceUnavailable("Microphone input needs: pip install sounddevice numpy") from exc
        self.silence_ms = silence_ms
        self.max_speech_ms = max_speech_ms
        self.device = device
        self.noise_floor = None

    def calibrate(self, seconds=0.6, timeout=10.0):
        """Measure room noise so the speech threshold fits this microphone.

        Opening the device runs in a helper thread with a deadline: a virtual
        or remote-desktop microphone (or a pending macOS permission prompt) can
        block CoreAudio indefinitely, and the caller should fall back to typed
        input instead of hanging.
        """
        import numpy as np
        import sounddevice as sd

        result = {}

        def capture():
            try:
                audio = sd.rec(int(seconds * SAMPLE_RATE), samplerate=SAMPLE_RATE, channels=1,
                               dtype="float32", device=self.device)
                sd.wait()
                result["audio"] = audio
            except Exception as exc:  # surfaced to the caller below
                result["error"] = exc

        worker = threading.Thread(target=capture, daemon=True)
        worker.start()
        worker.join(timeout)
        if worker.is_alive():
            raise VoiceUnavailable(
                f"microphone did not respond within {timeout:.0f}s "
                f"(device: {self.device if self.device is not None else 'default'}). "
                "Check microphone permission for your terminal, or pick another input with --mic-device."
            )
        if "error" in result:
            raise VoiceUnavailable(f"microphone error: {result['error']}") from result["error"]
        audio = result["audio"]
        frames = [rms_of(audio[i:i + FRAME_SAMPLES, 0]) for i in range(0, len(audio) - FRAME_SAMPLES + 1, FRAME_SAMPLES)]
        # Use a low percentile: a cough during calibration should not deafen us.
        self.noise_floor = float(np.percentile(frames, 30)) if frames else 0.005
        return self.noise_floor

    def record(self, wait_ms=None, on_speech_start=None, stop_event=None):
        """Return a float32 numpy array with the utterance, or None on timeout."""
        import numpy as np
        import sounddevice as sd

        if self.noise_floor is None:
            self.calibrate()
        endpointer = Endpointer(
            noise_floor=self.noise_floor,
            silence_ms=self.silence_ms,
            max_speech_ms=self.max_speech_ms,
            wait_ms=wait_ms,
        )
        preroll_frames = 10  # keep ~300 ms before speech so first syllables survive
        preroll, captured = [], []
        with sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32", blocksize=FRAME_SAMPLES, device=self.device) as stream:
            while True:
                if stop_event is not None and stop_event.is_set():
                    return None
                block, _ = stream.read(FRAME_SAMPLES)
                frame = block[:, 0].copy()
                before = endpointer.state
                state = endpointer.feed(rms_of(frame))
                if state == "waiting":
                    preroll.append(frame)
                    del preroll[:-preroll_frames]
                elif state == "timeout":
                    return None
                else:
                    if before == "waiting":
                        captured.extend(preroll)
                        if on_speech_start:
                            on_speech_start()
                    captured.append(frame)
                    if state == "done":
                        break
        return np.concatenate(captured) if captured else None


##############################
#### Speech-to-text ##########
##############################
class WhisperSTT:
    """Local transcription with faster-whisper (model downloads once, then offline)."""

    def __init__(self, model_size="small", language="ko", device="auto", compute_type=None):
        try:
            from faster_whisper import WhisperModel
        except Exception as exc:
            raise VoiceUnavailable("Speech recognition needs: pip install faster-whisper") from exc
        if device == "auto":
            device = "cpu"
            try:
                import ctranslate2

                if ctranslate2.get_cuda_device_count() > 0:
                    device = "cuda"
            except Exception:
                pass
        compute_type = compute_type or ("float16" if device == "cuda" else "int8")
        self.model = WhisperModel(model_size, device=device, compute_type=compute_type)
        self.language = None if language in (None, "", "auto") else language
        self.hint_words = ""

    def set_hints(self, words):
        """Bias recognition toward the names in this workspace."""
        self.hint_words = ", ".join(dict.fromkeys(str(word) for word in words if word))[:600]

    def transcribe(self, audio):
        prompt = CODING_VOCABULARY + (", " + self.hint_words if self.hint_words else "")
        segments, _ = self.model.transcribe(
            audio,
            language=self.language,
            beam_size=5,
            vad_filter=True,
            condition_on_previous_text=False,
            initial_prompt=prompt,
        )
        return " ".join(segment.text.strip() for segment in segments).strip()


##############################
#### Text-to-speech ##########
##############################
class NullTTS:
    """No audio; used with --tts none and in tests."""

    name = "none"

    def speak(self, text, block=False):
        return None

    def stop(self):
        return None

    def wait(self, timeout=None):
        return True

    def is_speaking(self):
        return False

    def close(self):
        return None


WINDOWS_TTS_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
$s.Rate = [int]$env:MINI_AGENT_TTS_RATE
$culture = $env:MINI_AGENT_TTS_CULTURE
$pick = $s.GetInstalledVoices() | Where-Object { $_.Enabled -and $_.VoiceInfo.Culture.Name -eq $culture } | Select-Object -First 1
if ($pick) { $s.SelectVoice($pick.VoiceInfo.Name) }
[Console]::Out.WriteLine('READY ' + $s.Voice.Name)
[Console]::Out.Flush()
while ($true) {
  $line = [Console]::In.ReadLine()
  if ($null -eq $line) { break }
  if ($line.Length -eq 0) { continue }
  $text = [System.Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($line))
  try { $s.Speak($text) } catch {}
  [Console]::Out.WriteLine('DONE')
  [Console]::Out.Flush()
}
"""

CULTURES = {"ko": "ko-KR", "en": "en-US", "ja": "ja-JP", "zh": "zh-CN"}


class WindowsTTS:
    """Windows SAPI voices through one long-lived PowerShell process.

    PowerShell is slow to start, so the process stays warm between sentences.
    stop() kills it (that is the only reliable way to cut SAPI off mid-word)
    and the next speak() starts a new one.
    """

    name = "windows-sapi"

    def __init__(self, language="ko", rate=1):
        self.language = language
        self.rate = rate
        self.process = None
        self.voice = None
        self.done = threading.Event()
        self.done.set()
        self.lock = threading.Lock()
        self.start()

    def start(self):
        env = dict(os.environ, MINI_AGENT_TTS_RATE=str(self.rate), MINI_AGENT_TTS_CULTURE=CULTURES.get(self.language, self.language or ""))
        encoded = base64.b64encode(WINDOWS_TTS_SCRIPT.encode("utf-16-le")).decode("ascii")
        self.process = subprocess.Popen(
            ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-EncodedCommand", encoded],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        ready = threading.Event()
        threading.Thread(target=self._read, args=(self.process, ready), daemon=True).start()
        return ready

    def _read(self, process, ready):
        for line in process.stdout:
            line = line.strip()
            if line.startswith("READY"):
                self.voice = line[6:] or None
                ready.set()
            elif line == "DONE" and process is self.process:
                self.done.set()
        ready.set()
        if process is self.process:
            self.done.set()

    def speak(self, text, block=False):
        text = str(text or "").strip()
        if not text:
            return
        with self.lock:
            if self.process is None or self.process.poll() is not None:
                self.start()
            self.done.clear()
            try:
                self.process.stdin.write(base64.b64encode(text.encode("utf-8")).decode("ascii") + "\n")
                self.process.stdin.flush()
            except (OSError, ValueError):
                self.done.set()
                return
        if block:
            self.wait()

    def wait(self, timeout=None):
        return self.done.wait(timeout)

    def is_speaking(self):
        return not self.done.is_set()

    def stop(self):
        with self.lock:
            if self.is_speaking() and self.process is not None:
                self.process.kill()
                self.process = None
            self.done.set()

    def close(self):
        with self.lock:
            if self.process is not None:
                try:
                    self.process.stdin.close()
                except OSError:
                    pass
                self.process.kill()
                self.process = None
            self.done.set()


class CommandTTS:
    """One process per sentence: macOS `say` or Linux `espeak-ng`/`espeak`."""

    def __init__(self, command_builder, name):
        self.command_builder = command_builder
        self.name = name
        self.process = None
        self.lock = threading.Lock()

    def speak(self, text, block=False):
        text = str(text or "").strip()
        if not text:
            return
        self.stop()
        with self.lock:
            self.process = subprocess.Popen(self.command_builder(text), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if block:
            self.wait()

    def wait(self, timeout=None):
        process = self.process
        if process is None:
            return True
        try:
            process.wait(timeout)
            return True
        except subprocess.TimeoutExpired:
            return False

    def is_speaking(self):
        return self.process is not None and self.process.poll() is None

    def stop(self):
        with self.lock:
            if self.is_speaking():
                self.process.kill()
            self.process = None

    def close(self):
        self.stop()


MAC_VOICES = {"ko": "Yuna", "en": "Samantha", "ja": "Kyoko", "zh": "Tingting"}


def build_tts(kind="system", language="ko", rate=1):
    """Pick a text-to-speech engine. Falls back to NullTTS when none is available."""
    if kind == "none":
        return NullTTS()
    if sys.platform == "win32":
        return WindowsTTS(language=language, rate=rate)
    if sys.platform == "darwin" and shutil.which("say"):
        voice = MAC_VOICES.get(language)
        words_per_minute = str(175 + 25 * rate)
        return CommandTTS(lambda text: ["say", *(["-v", voice] if voice else []), "-r", words_per_minute, text], "macos-say")
    for program in ("espeak-ng", "espeak"):
        if shutil.which(program):
            return CommandTTS(lambda text, program=program: [program, "-v", language or "en", "-s", str(170 + 20 * rate), text], program)
    return NullTTS()


def wait_quietly(tts, poll=0.05):
    """Block until speech ends; Ctrl+C stops the voice instead of the program."""
    try:
        while tts.is_speaking():
            time.sleep(poll)
    except KeyboardInterrupt:
        tts.stop()
