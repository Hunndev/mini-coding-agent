"""Voice front-end for the mini coding agent: talk to it, hear it answer.

    mini-voice-agent                    # Enter = speak, or type a request
    mini-voice-agent --hands-free       # always listening, no keyboard needed
    mini-voice-agent --input text       # type, but hear the answers
    mini-voice-agent --tts none         # speak, but read the answers

The coding work itself is done by MiniAgent (mini_coding_agent.py). This file
only turns speech into requests, requests into progress the developer can
follow without looking, and answers into a short spoken summary while the
full details (code, paths, diffs) stay on screen.
"""

import json
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

from mini_coding_agent import IGNORED_PATH_NAMES, build_agent, build_arg_parser, build_welcome, clip, middle, model_for
from voice_io import (
    MicrophoneRecorder,
    VoiceUnavailable,
    WhisperSTT,
    build_tts,
    missing_voice_packages,
    spoken_reply,
    to_speech,
    wait_quietly,
)

##############################
#### Messages ################
##############################
MESSAGES = {
    "ko": {
        "greeting": "안녕하세요. 음성 코딩 에이전트입니다. 무엇을 도와드릴까요?",
        "prompt": "\n[Enter: 말하기 | 텍스트 입력] > ",
        "text_prompt": "\nmini-voice-agent> ",
        "listening": "  (듣고 있어요... 말을 마치면 자동으로 끝나요)",
        "hands_free_listening": "\n  (듣고 있어요... Ctrl+C로 종료)",
        "transcribing": "  (인식 중...)",
        "not_heard": "  (아무 말도 들리지 않았어요)",
        "ack": "네, 확인해 볼게요.",
        "thinking": "생각 중",
        "interrupted": "작업을 중단했어요.",
        "model_error": "모델 서버에 연결하지 못했어요. 화면의 오류를 확인해 주세요.",
        "fallback": "기본 모델에 연결하지 못해서 예비 모델로 전환할게요.",
        "approve_again": "네 또는 아니요로 대답해 주세요.",
        "approve_yes": "진행할게요.",
        "approve_no": "취소했어요.",
        "approve_typed": "  승인할까요? [y/N/네/아니요] ",
        "nothing_to_repeat": "아직 드린 답변이 없어요.",
        "reset": "대화를 초기화했어요. 새로 시작해요.",
        "goodbye": "수고하셨어요. 다음에 또 불러주세요.",
        "memory_empty": "아직 진행 중인 작업이 없어요.",
        "memory": "지금 작업은 {task} 입니다. 최근에 다룬 파일은 {files} 입니다.",
        "memory_no_files": "지금 작업은 {task} 입니다.",
        "help_spoken": "말로 코딩 작업을 요청하시면 돼요. 그만, 다시, 자세히, 초기화, 종료 같은 명령도 알아들어요.",
        "voice_fallback": "음성 입력을 사용할 수 없어 텍스트 입력으로 전환합니다: {error}",
        "loading_stt": "음성 인식 모델({model}) 불러오는 중... 처음 한 번은 다운로드합니다.",
        "calibrating": "주변 소음 측정 중... 잠시 조용히 해 주세요.",
        "actions": {
            "write_file": "{path} 파일을 작성하려고 해요. 진행할까요?",
            "patch_file": "{path} 파일을 수정하려고 해요. 진행할까요?",
            "run_shell": "명령어 {command} 를 실행하려고 해요. 진행할까요?",
            "default": "{name} 작업을 실행하려고 해요. 진행할까요?",
        },
        "tools": {
            "list_files": "파일 목록 확인: {path}",
            "read_file": "파일 읽기: {path}",
            "search": "검색: {pattern}",
            "run_shell": "명령 실행: {command}",
            "write_file": "파일 작성: {path}",
            "patch_file": "파일 수정: {path}",
            "git_info": "git {command}",
            "delegate": "하위 에이전트에게 조사 위임: {task}",
        },
        "narration": {
            "list_files": "파일 목록을 보고 있어요.",
            "read_file": "파일을 읽고 있어요.",
            "search": "코드를 검색하고 있어요.",
            "run_shell": "명령을 실행하고 있어요.",
            "write_file": "파일을 쓰고 있어요.",
            "patch_file": "파일을 고치고 있어요.",
            "git_info": "깃 기록을 보고 있어요.",
            "delegate": "따로 조사를 맡겼어요.",
        },
    },
    "en": {
        "greeting": "Hi, I'm your voice coding agent. What are we working on?",
        "prompt": "\n[Enter: speak | type a request] > ",
        "text_prompt": "\nmini-voice-agent> ",
        "listening": "  (listening... stops when you pause)",
        "hands_free_listening": "\n  (listening... Ctrl+C to quit)",
        "transcribing": "  (transcribing...)",
        "not_heard": "  (didn't hear anything)",
        "ack": "Okay, let me check.",
        "thinking": "thinking",
        "interrupted": "Stopped.",
        "model_error": "I couldn't reach the model server. See the error on screen.",
        "fallback": "The main model failed, switching to the backup model.",
        "approve_again": "Please answer yes or no.",
        "approve_yes": "Going ahead.",
        "approve_no": "Cancelled.",
        "approve_typed": "  Approve? [y/N] ",
        "nothing_to_repeat": "I haven't answered anything yet.",
        "reset": "Conversation cleared. Starting fresh.",
        "goodbye": "Good work. See you next time.",
        "memory_empty": "Nothing in progress yet.",
        "memory": "We're working on {task}. Recent files: {files}.",
        "memory_no_files": "We're working on {task}.",
        "help_spoken": "Just say what you want done. I also understand stop, repeat, details, reset and exit.",
        "voice_fallback": "Voice input unavailable, switching to typed input: {error}",
        "loading_stt": "Loading speech model ({model})... downloads once on first use.",
        "calibrating": "Measuring room noise... please stay quiet.",
        "actions": {
            "write_file": "I want to write {path}. Go ahead?",
            "patch_file": "I want to edit {path}. Go ahead?",
            "run_shell": "I want to run {command}. Go ahead?",
            "default": "I want to run {name}. Go ahead?",
        },
        "tools": {
            "list_files": "list files: {path}",
            "read_file": "read: {path}",
            "search": "search: {pattern}",
            "run_shell": "run: {command}",
            "write_file": "write: {path}",
            "patch_file": "edit: {path}",
            "git_info": "git {command}",
            "delegate": "delegate: {task}",
        },
        "narration": {
            "list_files": "Looking at the files.",
            "read_file": "Reading a file.",
            "search": "Searching the code.",
            "run_shell": "Running a command.",
            "write_file": "Writing a file.",
            "patch_file": "Editing a file.",
            "git_info": "Checking git.",
            "delegate": "Delegating a look-around.",
        },
    },
}

HELP_TEXT = "\n".join([
    "Voice commands (say or type):",
    "  그만 / stop          stop talking",
    "  다시 / repeat        repeat the last answer",
    "  자세히 / details     read the full answer aloud",
    "  상태 / memory        what are we working on",
    "  초기화 / reset       clear the conversation",
    "  도움말 / help        this help",
    "  종료 / exit          quit",
    "Anything else is a coding request for the agent.",
])

##############################
#### Understanding speech ####
##############################
COMMANDS = {
    "stop": {"그만", "그만해", "멈춰", "멈춰요", "조용", "조용히", "스톱", "스탑", "stop", "stopit", "shutup", "quiet"},
    "repeat": {"다시", "다시말", "다시말해", "뭐라고", "한번더", "다시한번", "repeat", "again", "sayagain"},
    "details": {"자세히", "자세히말", "자세히읽어", "전부읽어", "다읽어", "전체읽어", "details", "readall", "moredetail"},
    "memory": {"메모리", "기억", "상태", "뭐하고있었지", "지금뭐하고있어", "어디까지했지", "status", "memory"},
    "reset": {"초기화", "리셋", "새로시작", "처음부터", "reset", "startover"},
    "help": {"도움말", "명령어", "도움", "뭐할수있어", "help"},
    "exit": {"종료", "끝", "끝내자", "그만하자", "나가기", "잘가", "바이바이", "exit", "quit", "goodbye", "bye"},
}
SLASH_COMMANDS = {"/stop": "stop", "/repeat": "repeat", "/details": "details", "/memory": "memory",
                  "/reset": "reset", "/help": "help", "/exit": "exit", "/quit": "exit"}
# Endings people add to a command word: "다시 말해줘", "종료해 주세요", "그만해".
COMMAND_ENDINGS = ("해주세요", "해줄래", "해줘요", "해줘", "주세요", "줘요", "줘", "할래", "하자", "해요", "해", "요", "please")

YES_WORDS = ("네", "예", "응", "어", "그래", "좋아", "좋습니다", "승인", "진행", "해줘", "해 줘", "하세요", "오케이", "콜", "물론",
             "yes", "yeah", "yep", "sure", "ok", "okay", "go ahead", "approve")
NO_WORDS = ("아니", "아뇨", "아니요", "안돼", "안 돼", "안 해", "하지마", "하지 마", "취소", "거절", "멈춰", "그만", "싫어", "잠깐",
            "no", "nope", "don't", "cancel", "stop", "deny")


def normalize(text):
    return re.sub(r"[\s\W_]+", "", str(text or "").lower())


def match_command(text):
    """Map a short utterance to a session command, or None for a coding request."""
    stripped = str(text or "").strip()
    if stripped.lower() in SLASH_COMMANDS:
        return SLASH_COMMANDS[stripped.lower()]
    key = normalize(stripped)
    if not key or len(key) > 12:  # long sentences are requests, even if they contain "다시"
        return None
    candidates = [key]
    for ending in COMMAND_ENDINGS:
        if key.endswith(ending) and len(key) > len(ending):
            candidates.append(key[: -len(ending)])
    for candidate in candidates:
        for command, phrases in COMMANDS.items():
            if candidate in phrases:
                return command
    return None


def parse_yes_no(text):
    """True for yes, False for no, None when the answer is unclear."""
    lowered = str(text or "").strip().lower()
    if not lowered:
        return None
    if lowered in {"y", "ㅇ", "ㅇㅇ"}:
        return True
    if lowered in {"n", "ㄴ", "ㄴㄴ"}:
        return False
    words = re.findall(r"[\w']+", lowered)
    # Check "no" first: "하지 마" contains "하", "안 돼요" is a no.
    for phrase in NO_WORDS:
        if (" " in phrase or not phrase.isascii()) and phrase in lowered or phrase in words:
            return False
    for phrase in YES_WORDS:
        if not phrase.isascii():
            if lowered.startswith(phrase) or phrase in words:
                return True
        elif phrase in words or (" " in phrase and phrase in lowered):
            return True
    return None


def fill(template, args):
    values = {key: middle(value, 60) for key, value in (args or {}).items() if isinstance(value, (str, int, float))}
    try:
        return template.format_map(DefaultDict(values))
    except Exception:
        return template


class DefaultDict(dict):
    def __missing__(self, key):
        return "."


def resolve_model(host, requested, timeout=3):
    """Use the requested Ollama model if it is installed, else the first one that is.

    Returns (model, note) where note explains a substitution, or None.
    """
    try:
        with urllib.request.urlopen(host.rstrip("/") + "/api/tags", timeout=timeout) as response:
            names = [item.get("name", "") for item in json.loads(response.read().decode("utf-8")).get("models", [])]
    except Exception:
        return requested, None
    names = [name for name in names if name]
    if not names or requested in names or f"{requested}:latest" in names:
        return requested, None
    return names[0], f"Model '{requested}' is not installed in Ollama; using '{names[0]}' (installed: {', '.join(names)})."


def workspace_hints(root, limit=80):
    """File and folder names that speech recognition should know how to spell."""
    root = Path(root)
    names = []
    try:
        result = subprocess.run(["git", "ls-files"], cwd=root, capture_output=True, text=True, timeout=5)
        paths = result.stdout.splitlines() if result.returncode == 0 else []
    except Exception:
        paths = []
    if not paths:
        paths = [str(item.relative_to(root)) for item in root.iterdir() if item.name not in IGNORED_PATH_NAMES]
    for raw in paths:
        for part in Path(raw).parts:
            if part not in IGNORED_PATH_NAMES and not part.startswith("."):
                names.append(part)
    return list(dict.fromkeys(names))[:limit]


##############################
#### Listeners ###############
##############################
class TextListener:
    """Typed input. Answers are still spoken if TTS is on."""

    def __init__(self, tts, messages):
        self.tts = tts
        self.messages = messages

    def listen(self):
        try:
            line = input(self.messages["text_prompt"])
        except EOFError:
            return None
        self.tts.stop()
        return line.strip()

    def listen_answer(self):
        wait_quietly(self.tts)
        try:
            return input(self.messages["approve_typed"]).strip()
        except EOFError:
            return None


class VoiceListener:
    """Microphone + Whisper. Enter-to-talk by default, or always-on (hands-free)."""

    def __init__(self, tts, messages, recorder, stt, hands_free=False):
        self.tts = tts
        self.messages = messages
        self.recorder = recorder
        self.stt = stt
        self.hands_free = hands_free

    def hear(self, wait_ms):
        print(self.messages["hands_free_listening" if self.hands_free and wait_ms is None else "listening"], flush=True)
        audio = self.recorder.record(wait_ms=wait_ms)
        if audio is None:
            print(self.messages["not_heard"], flush=True)
            return ""
        print(self.messages["transcribing"], flush=True)
        return self.stt.transcribe(audio).strip()

    def listen(self):
        if self.hands_free:
            wait_quietly(self.tts)  # never transcribe our own voice
            try:
                return self.hear(wait_ms=None)
            except KeyboardInterrupt:
                return None
        try:
            line = input(self.messages["prompt"])
        except EOFError:
            return None
        self.tts.stop()  # pressing Enter interrupts the agent mid-sentence
        if line.strip():
            return line.strip()
        return self.hear(wait_ms=8000)

    def listen_answer(self):
        wait_quietly(self.tts)
        heard = self.hear(wait_ms=7000)
        if heard:
            return heard
        try:
            return input(self.messages["approve_typed"]).strip()
        except EOFError:
            return None


##############################
#### Conversation ############
##############################
class VoiceSession:
    def __init__(self, tts, listener=None, language="ko", narrate="brief", hands_free=False, out=None):
        self.tts = tts
        self.listener = listener
        self.language = language if language in MESSAGES else "en"
        self.messages = MESSAGES[self.language]
        self.narrate = narrate
        self.hands_free = hands_free
        self.out = out or sys.stdout
        self.agent = None
        self.last_spoken = None
        self.last_details = None

    def print(self, *parts, **kwargs):
        print(*parts, file=self.out, flush=True, **kwargs)

    def say(self, text, block=False):
        self.tts.speak(text, block=block)

    # Hooks given to MiniAgent -------------------------------------------
    def on_event(self, event):
        kind = event.get("type")
        indent = "    " * (1 + event.get("depth", 0))
        if kind == "thinking":
            self.print(f"{indent}... {self.messages['thinking']} (step {event.get('step')})")
        elif kind == "tool_start":
            name = event.get("name", "")
            template = self.messages["tools"].get(name, name + " {path}")
            self.print(f"{indent}> {fill(template, event.get('args'))}")
            if self.narrate == "full" and event.get("depth", 0) == 0 and not self.tts.is_speaking():
                self.say(self.messages["narration"].get(name, ""))
        elif kind == "tool_end":
            result = str(event.get("result", ""))
            if result.startswith("error:"):
                self.print(f"{indent}! {clip(result.splitlines()[0], 160)}")
        elif kind == "retry":
            self.print(f"{indent}! retry: {clip(str(event.get('notice', '')), 100)}")

    def on_fallback_model(self, index, next_client, error):
        from model_providers import describe

        self.print(f"\n  [fallback] {describe(next_client)} <- {clip(str(error), 160)}")
        if self.narrate != "off" and not self.tts.is_speaking():
            self.say(self.messages["fallback"])

    def approve(self, name, args):
        self.tts.stop()
        self.print(f"\n  [approval] {name}")
        for key, value in (args or {}).items():
            self.print(f"    {key}: {clip(value, 600)}")
        actions = self.messages["actions"]
        question = fill(actions.get(name, actions["default"]), {"name": name, **(args or {})})
        for attempt in range(2):
            self.say(question if attempt == 0 else self.messages["approve_again"])
            answer = self.listener.listen_answer()
            if answer is None:
                return False
            self.print(f"  [you] {answer}")
            decision = parse_yes_no(answer)
            if decision is not None:
                self.say(self.messages["approve_yes" if decision else "approve_no"])
                return decision
        self.say(self.messages["approve_no"])
        return False

    # Turn handling ------------------------------------------------------
    def handle_request(self, text):
        self.tts.stop()
        if self.narrate != "off":
            self.say(self.messages["ack"])
        try:
            answer = self.agent.ask(text)
        except KeyboardInterrupt:
            self.tts.stop()
            self.print("\n  (interrupted)")
            self.say(self.messages["interrupted"])
            return None
        except RuntimeError as exc:
            self.print(str(exc), file=sys.stderr) if self.out is sys.stdout else self.print(str(exc))
            self.say(self.messages["model_error"])
            return None
        spoken, details = spoken_reply(answer, self.language)
        self.last_spoken, self.last_details = spoken, details
        self.print("\n[agent]")
        self.print(details or spoken)
        self.tts.stop()
        self.say(spoken)
        return answer

    def handle_command(self, command):
        if command == "stop":
            self.tts.stop()
        elif command == "repeat":
            self.say(self.last_spoken or self.messages["nothing_to_repeat"])
        elif command == "details":
            if self.last_details:
                self.say(to_speech(self.last_details, self.language, limit=1500))
            else:
                self.say(self.messages["nothing_to_repeat"])
        elif command == "memory":
            self.print(self.agent.memory_text())
            memory = self.agent.session["memory"]
            if not memory["task"]:
                self.say(self.messages["memory_empty"])
            else:
                files = ", ".join(Path(path).name for path in memory["files"][-3:])
                key = "memory" if files else "memory_no_files"
                self.say(self.messages[key].format(task=clip(memory["task"], 80), files=files))
        elif command == "reset":
            self.agent.reset()
            self.last_spoken = self.last_details = None
            self.say(self.messages["reset"])
        elif command == "help":
            self.print(HELP_TEXT)
            self.say(self.messages["help_spoken"])
        elif command == "exit":
            self.tts.stop()
            self.say(self.messages["goodbye"])
            self.tts.wait(6)
            return "exit"
        return None

    def handle(self, text):
        """Handle one utterance; returns 'exit' when the session should end."""
        command = match_command(text)
        if command:
            return self.handle_command(command)
        self.handle_request(text)
        return None

    def run(self, one_shot=None):
        if one_shot:
            self.print(f"\n[you] {one_shot}")
            self.handle_request(one_shot)
            wait_quietly(self.tts)
            return 0
        self.say(self.messages["greeting"])
        try:
            while True:
                text = self.listener.listen()
                if text is None:
                    break
                if not text:
                    continue
                if not text.startswith("/"):
                    self.print(f"[you] {text}")
                if self.handle(text) == "exit":
                    break
                if self.hands_free:
                    wait_quietly(self.tts)
        except KeyboardInterrupt:
            self.print("")
        finally:
            self.tts.stop()
        return 0


##############################
#### CLI #####################
##############################
def build_voice_arg_parser():
    parser = build_arg_parser()
    parser.description = "Voice conversation coding agent (local Ollama or any OpenAI-compatible provider)."
    voice = parser.add_argument_group("voice")
    voice.add_argument("--input", choices=("voice", "text"), default="voice", help="How you talk to the agent.")
    voice.add_argument("--hands-free", action="store_true", help="Listen continuously instead of Enter-to-talk.")
    voice.add_argument("--tts", choices=("system", "none"), default="system", help="Speak answers with the OS voice, or not at all.")
    voice.add_argument("--lang", default="ko", help="Conversation language (ko, en, ...).")
    voice.add_argument("--stt-model", default="small", help="faster-whisper model: tiny, base, small, medium, large-v3-turbo.")
    voice.add_argument("--stt-device", default="auto", help="Whisper device: auto, cpu or cuda.")
    voice.add_argument("--voice-rate", type=int, default=1, help="Speech rate (-10..10).")
    voice.add_argument("--silence-ms", type=int, default=900, help="Pause length that ends an utterance.")
    voice.add_argument("--mic-device", default=None,
                       help="Input device index or name substring (default: system default). List with: python -m sounddevice")
    voice.add_argument("--narrate", choices=("off", "brief", "full"), default="brief",
                       help="brief: say 'checking' when work starts; full: also announce each tool.")
    return parser


def build_listener(args, tts, messages):
    if args.input == "text":
        return TextListener(tts, messages)
    missing = missing_voice_packages()
    if missing:
        print(messages["voice_fallback"].format(error="pip install " + " ".join(missing)), file=sys.stderr)
        return TextListener(tts, messages)
    try:
        print(messages["loading_stt"].format(model=args.stt_model), flush=True)
        stt = WhisperSTT(model_size=args.stt_model, language=args.lang, device=args.stt_device)
        mic = args.mic_device
        if mic is not None and str(mic).isdigit():
            mic = int(mic)
        recorder = MicrophoneRecorder(silence_ms=args.silence_ms, device=mic)
        print(messages["calibrating"], flush=True)
        recorder.calibrate()
    except (VoiceUnavailable, Exception) as exc:
        print(messages["voice_fallback"].format(error=exc), file=sys.stderr)
        return TextListener(tts, messages)
    return VoiceListener(tts, messages, recorder, stt, hands_free=args.hands_free)


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except AttributeError:
            pass
    args = build_voice_arg_parser().parse_args(argv)
    # For the local Ollama provider, swap an uninstalled default for one that is
    # installed. Cloud providers keep their requested model untouched.
    if args.provider == "ollama":
        args.model, note = resolve_model(args.base_url or args.host, model_for(args, "ollama"))
        if note:
            print(note, file=sys.stderr)

    tts = build_tts(args.tts, language=args.lang, rate=args.voice_rate)
    session = VoiceSession(tts, language=args.lang, narrate=args.narrate, hands_free=args.hands_free)
    try:
        agent = build_agent(
            args,
            voice_mode=True,
            language=args.lang,
            approver=session.approve,
            on_event=session.on_event,
            on_fallback=session.on_fallback_model,
        )
        session.agent = agent
        display_model = f"{args.provider}:{model_for(args, args.provider)}"
        print(build_welcome(agent, model=display_model, host=args.base_url or args.host))
        listener = build_listener(args, tts, session.messages)
        session.listener = listener
        if isinstance(listener, VoiceListener):
            hint_root = agent.workspace.repo_root
            listener.stt.set_hints(workspace_hints(hint_root))
        mode = "hands-free" if getattr(listener, "hands_free", False) else ("voice (Enter to talk)" if isinstance(listener, VoiceListener) else "text")
        fallback = f" | fallback: {args.fallback}" if args.fallback else ""
        print(f"input: {mode} | speech: {tts.name} | model: {display_model}{fallback} | lang: {args.lang} | say 'help' or type /help")
        prompt = " ".join(args.prompt).strip()
        return session.run(one_shot=prompt or None)
    finally:
        tts.close()


if __name__ == "__main__":
    raise SystemExit(main())
