"""Apply the assistant constitution (constitution.py) to a WEBIG.AI checkout.

    python integrations/weaid/apply_constitution.py ~/Desktop/WEBIG.AI

1. Links this repo's constitution.py into WEBIG.AI as core/weaid_constitution.py
   (one source of truth for the text and the stop words).
2. Puts the constitution at the top of core/prompt.txt as [CONSTITUTION].
3. Article 1 in code, not only in the prompt:
   - spoken input: when the recognised utterance is only a stop command
     ("멈춰", "스탑", "stop", ...), the local pipeline interrupts instead of
     sending it to the model, and goes back to listening;
   - typed input: the same, before anything is sent.

Safe to run more than once: every change sits between WEAID CONSTITUTION
markers and is skipped when already present. If WEBIG.AI's code has changed so
that an anchor is not found, nothing is half-applied for that file and the
script exits with an error naming it.
"""

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))
from constitution import constitution_text  # noqa: E402

MARK = "WEAID CONSTITUTION"


def patch(path, anchor, insert, before=True):
    text = path.read_text(encoding="utf-8")
    if MARK in text and insert.strip() in text:
        return "already applied"
    if text.count(anchor) != 1:
        raise SystemExit(f"{path}: anchor not found exactly once:\n{anchor}")
    new = insert + anchor if before else anchor + insert
    path.write_text(text.replace(anchor, new), encoding="utf-8")
    return "patched"


def apply_prompt(root):
    path = root / "core" / "prompt.txt"
    text = path.read_text(encoding="utf-8")
    start, end = f"# >>> {MARK}", f"# <<< {MARK}"
    block = f"{start} (integrations/weaid/apply_constitution.py)\n[CONSTITUTION]\n{constitution_text()}\n{end}\n\n"
    if start in text:
        head, rest = text.split(start, 1)
        tail = rest.split(end, 1)[1].lstrip("\n")
        text = head + block + tail
        status = "updated"
    else:
        first, _, rest = text.partition("\n")
        text = first + "\n\n" + block + rest.lstrip("\n")
        status = "patched"
    path.write_text(text, encoding="utf-8")
    return status


def main(argv):
    if len(argv) != 2:
        print(__doc__)
        return 2
    root = Path(argv[1]).expanduser().resolve()

    link = root / "core" / "weaid_constitution.py"
    if link.is_symlink() or link.exists():
        link.unlink()
    link.symlink_to(REPO_ROOT / "constitution.py")
    print("linked   core/weaid_constitution.py")

    print("prompt  ", apply_prompt(root))

    engine = root / "providers" / "engine_pipeline.py"
    print("engine  ", patch_engine(engine))

    main_py = root / "main.py"
    print("main     wire  ", patch(
        main_py,
        anchor="        engine.auto_turn = not self._ptt_enabled\n",
        insert=(
            f"        # >>> {MARK} article 1: spoken stop commands use the full interrupt\n"
            "        engine.on_stop_command = self.interrupt\n"
            f"        # <<< {MARK}\n"
        ),
        before=False,
    ))
    print("main     typed ", patch(
        main_py,
        anchor="    def _on_text_command(self, text: str):\n",
        insert=(
            f"        # >>> {MARK} article 1: a typed stop command stops, even when asleep\n"
            "        from core.weaid_constitution import is_stop_command as _weaid_is_stop\n"
            "        if _weaid_is_stop(text):\n"
            "            self.interrupt()\n"
            "            return\n"
            f"        # <<< {MARK}\n"
        ),
        before=False,
    ))
    return 0


def patch_engine(engine):
    return patch(
        engine,
        anchor='        self._timing["stt"] = time.monotonic() - t0\n',
        insert=(
            f'        # >>> {MARK} article 1: a bare stop command interrupts, never reaches the model\n'
            '        from core.weaid_constitution import is_stop_command as _weaid_is_stop\n'
            '        if text and _weaid_is_stop(text):\n'
            '            await self._emit(Msg.heard(text))\n'
            '            stop = getattr(self, "on_stop_command", None) or self.interrupt\n'
            '            try:\n'
            '                stop()\n'
            '            except Exception as e:\n'
            '                print(f"[Constitution] stop failed: {e!r}")\n'
            '            return text\n'
            f'        # <<< {MARK}\n'
        ),
        before=False,
    )


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
