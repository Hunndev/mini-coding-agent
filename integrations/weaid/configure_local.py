"""Write WeAid's local-engine settings into a WEBIG.AI folder.

Run with WEBIG.AI's own Python, from inside its folder:

    cd ~/Desktop/WEBIG.AI && .venv/bin/python /path/to/configure_local.py \
        [--model qwen4:35b-a3b] [--voice Yuna] [--stt-model small]

Sets the local pipeline: Whisper (speech in) -> Ollama model -> macOS voice
(speech out), and marks the install as needing no Gemini key. Other settings
already in config/api_keys.json are kept.
"""

import argparse
import os
import platform
import sys

sys.path.insert(0, os.getcwd())

from memory import config_manager as cm  # noqa: E402  (WEBIG.AI module)
from providers import registry  # noqa: E402

LLM, STT, TTS = "openai_compat@ollama", "whisper@local", "system_tts@system"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--model", default="qwen4:35b-a3b")
    parser.add_argument("--voice", default="Yuna")
    parser.add_argument("--stt-model", default="small")
    parser.add_argument("--base-url", default="http://127.0.0.1:11434/v1")
    args = parser.parse_args(argv)

    os_name = {"darwin": "mac", "windows": "windows"}.get(platform.system().lower(), "linux")
    # dashboard_https: a browser only gives a page the microphone over HTTPS, and the
    # dashboard's phone microphone is the way to talk to WeAid on a Mac with no mic.
    cm.update_config(os_system=os_name, local_only=True, dashboard_https=True)
    cm.save_provider_config(LLM, {**registry.defaults(LLM), "catalog": "ollama",
                                  "base_url": args.base_url, "model": args.model,
                                  "max_tools": "14", "max_tool_chars": "12000"})
    cm.save_provider_config(STT, {**registry.defaults(STT), "backend": "local", "model": args.stt_model})
    cm.save_provider_config(TTS, {**registry.defaults(TTS), "voice": args.voice})
    cm.save_pipeline(stt=STT, llm=LLM, tts=TTS)
    cm.save_provider_mode(cm.PROVIDER_MODE_PIPELINE)
    cm.save_sidecar_provider(LLM)
    cm.save_coding_provider(LLM)

    ok = True
    for pid in (LLM, STT, TTS):
        missing = registry.missing_fields(pid, cm.get_provider_config(pid))
        ok = ok and not missing
        print(f"    {pid}: {'OK' if not missing else 'missing ' + ', '.join(missing)}")
    print("    mode:", cm.get_provider_mode())
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
