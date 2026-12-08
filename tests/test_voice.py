import io

from mini_coding_agent import FakeModelClient, MiniAgent, SessionStore, WorkspaceContext
from voice_agent import VoiceSession, match_command, parse_yes_no
from voice_io import Endpointer, NullTTS, split_answer, spoken_reply, to_speech


class RecordingTTS(NullTTS):
    def __init__(self):
        self.spoken = []

    def speak(self, text, block=False):
        self.spoken.append(text)


class ScriptedListener:
    def __init__(self, utterances=(), answers=()):
        self.utterances = list(utterances)
        self.answers = list(answers)

    def listen(self):
        return self.utterances.pop(0) if self.utterances else None

    def listen_answer(self):
        return self.answers.pop(0) if self.answers else None


def build_session(tmp_path, outputs, utterances=(), answers=(), approval_policy="ask"):
    (tmp_path / "README.md").write_text("demo\n", encoding="utf-8")
    tts = RecordingTTS()
    session = VoiceSession(tts, ScriptedListener(utterances, answers), language="ko", out=io.StringIO())
    session.agent = MiniAgent(
        model_client=FakeModelClient(outputs),
        workspace=WorkspaceContext.build(tmp_path),
        session_store=SessionStore(tmp_path / ".mini-coding-agent" / "sessions"),
        approval_policy=approval_policy,
        voice_mode=True,
        language="ko",
        approver=session.approve,
        on_event=session.on_event,
    )
    return session, tts


def test_split_answer_separates_spoken_summary():
    spoken, details = split_answer("<say>테스트를 추가했어요.</say>\ntests/test_x.py 를 만들었습니다.")
    assert spoken == "테스트를 추가했어요."
    assert details == "tests/test_x.py 를 만들었습니다."


def test_to_speech_drops_code_and_markdown():
    text = "## 결과\n`foo()` 함수를 고쳤어요.\n```python\nprint('x')\n```\n자세한 건 https://example.com 참고"
    speech = to_speech(text, "ko")
    assert "print" not in speech and "```" not in speech and "#" not in speech
    assert "foo() 함수를 고쳤어요." in speech
    assert "코드는 화면에 표시했어요." in speech
    assert "링크" in speech


def test_spoken_reply_falls_back_to_shortened_details():
    long_text = "첫 문장입니다. " * 60
    spoken, details = spoken_reply(long_text, "ko")
    assert len(spoken) < 320
    assert spoken.endswith("나머지는 화면을 확인해 주세요.")
    assert details == long_text.strip()


def test_endpointer_detects_utterance_and_timeout():
    ep = Endpointer(noise_floor=0.002, silence_ms=90, frame_ms=30)
    states = [ep.feed(level) for level in [0.0, 0.2, 0.2, 0.2, 0.2, 0.0, 0.0, 0.0]]
    assert "speech" in states and states[-1] == "done"

    waiting = Endpointer(wait_ms=90, frame_ms=30)
    assert [waiting.feed(0.0) for _ in range(3)][-1] == "timeout"

    # A single click is not speech.
    click = Endpointer(start_frames=3, frame_ms=30)
    assert [click.feed(level) for level in [0.5, 0.0, 0.0]][-1] == "waiting"


def test_match_command_only_for_short_utterances():
    assert match_command("그만") == "stop"
    assert match_command("다시 말해줘") == "repeat"
    assert match_command("자세히 읽어줘") == "details"
    assert match_command("종료해 주세요") == "exit"
    assert match_command("/reset") == "reset"
    assert match_command("초기화 함수를 다시 작성해줘") is None
    assert match_command("README 파일 읽어줘") is None


def test_parse_yes_no():
    for text in ("네", "네, 진행해 주세요", "응", "좋아요", "yes", "Okay go ahead", "y"):
        assert parse_yes_no(text) is True, text
    for text in ("아니요", "아니 하지 마", "취소해", "안 돼요", "no", "n", "잠깐만"):
        assert parse_yes_no(text) is False, text
    assert parse_yes_no("음 글쎄") is None
    assert parse_yes_no("") is None


def test_voice_mode_prompt_asks_for_spoken_summary(tmp_path):
    session, _ = build_session(tmp_path, [])
    prefix = session.agent.prefix
    assert "<say>" in prefix
    assert "Korean" in prefix
    assert "speech recognition" in prefix


def test_voice_session_speaks_summary_and_prints_details(tmp_path):
    session, tts = build_session(
        tmp_path,
        [
            '<tool>{"name":"read_file","args":{"path":"README.md"}}</tool>',
            "<final><say>README는 데모 한 줄이에요.</say>README.md 내용: demo</final>",
        ],
    )
    session.handle("리드미 읽어줘")
    assert tts.spoken[0] == "네, 확인해 볼게요."
    assert tts.spoken[-1] == "README는 데모 한 줄이에요."
    printed = session.out.getvalue()
    assert "파일 읽기: README.md" in printed
    assert "README.md 내용: demo" in printed

    session.handle("다시")
    assert tts.spoken[-1] == "README는 데모 한 줄이에요."


def test_say_before_final_is_kept():
    kind, payload = MiniAgent.parse("<say>끝났어요.</say><final>상세 내용</final>")
    assert kind == "final"
    assert split_answer(payload) == ("끝났어요.", "상세 내용")


def test_voice_approval_yes_writes_file(tmp_path):
    session, tts = build_session(
        tmp_path,
        [
            '<tool name="write_file" path="hello.py"><content>print("hi")\n</content></tool>',
            "<final><say>파일을 만들었어요.</say>hello.py</final>",
        ],
        answers=["음...", "네 진행해"],
    )
    session.handle("hello.py 만들어줘")
    assert (tmp_path / "hello.py").read_text(encoding="utf-8") == 'print("hi")\n'
    assert "hello.py 파일을 작성하려고 해요. 진행할까요?" in tts.spoken
    assert "네 또는 아니요로 대답해 주세요." in tts.spoken
    assert "진행할게요." in tts.spoken


def test_voice_approval_no_blocks_write(tmp_path):
    session, tts = build_session(
        tmp_path,
        [
            '<tool name="write_file" path="hello.py"><content>x = 1\n</content></tool>',
            "<final><say>취소했어요.</say>no changes</final>",
        ],
        answers=["아니요"],
    )
    session.handle("hello.py 만들어줘")
    assert not (tmp_path / "hello.py").exists()
    tool_results = [item["content"] for item in session.agent.session["history"] if item["role"] == "tool"]
    assert tool_results == ["error: approval denied for write_file"]


def test_run_loop_handles_commands_and_exit(tmp_path):
    session, tts = build_session(tmp_path, [], utterances=["", "도움말", "상태", "종료"])
    assert session.run() == 0
    assert tts.spoken[0].startswith("안녕하세요")
    assert "아직 진행 중인 작업이 없어요." in tts.spoken
    assert tts.spoken[-1] == "수고하셨어요. 다음에 또 불러주세요."


def test_git_info_is_read_only(tmp_path):
    session, _ = build_session(tmp_path, [])
    agent = session.agent
    assert agent.git_args("git log --oneline -3") == ["log", "--oneline", "-3"]
    for bad in ("push", "commit -m x", "branch -D main", "diff --output=x.txt", "reset --hard"):
        result = agent.run_tool("git_info", {"command": bad})
        assert result.startswith("error: invalid arguments for git_info"), bad


def test_calibrate_times_out_on_unresponsive_microphone(monkeypatch):
    import threading

    import pytest

    sd = pytest.importorskip("sounddevice")
    pytest.importorskip("numpy")
    from voice_io import MicrophoneRecorder, VoiceUnavailable

    never = threading.Event()
    monkeypatch.setattr(sd, "rec", lambda *a, **k: never.wait(5))
    recorder = MicrophoneRecorder()
    with pytest.raises(VoiceUnavailable, match="did not respond"):
        recorder.calibrate(timeout=0.2)
    never.set()
