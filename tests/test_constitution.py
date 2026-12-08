import pytest

from constitution import ARTICLES_KO, constitution_text, is_stop_command
from mini_coding_agent import STOPPED_MESSAGE
from tests.test_mini_coding_agent import build_agent


@pytest.mark.parametrize("text", ["멈춰", "멈춰!", "스탑", "스탑.", "stop", "Stop!", " STOP ", "그만해", "stop it"])
def test_stop_commands_are_recognised(text):
    assert is_stop_command(text)


@pytest.mark.parametrize("text", ["", "stop 버튼 만들어줘", "멈춰있는 프로세스 찾아줘", "README 요약해줘"])
def test_requests_are_not_stop_commands(text):
    assert not is_stop_command(text)


def test_stop_command_never_reaches_the_model(tmp_path):
    agent = build_agent(tmp_path, [])  # FakeModelClient raises if it is called
    assert agent.ask("멈춰") == STOPPED_MESSAGE
    assert agent.session["history"] == []


def test_constitution_is_in_the_prompt(tmp_path):
    agent = build_agent(tmp_path, ["<final>ok</final>"])
    prompt = agent.prompt("hello")
    assert constitution_text() in prompt
    assert all(article in prompt for article in ARTICLES_KO)
