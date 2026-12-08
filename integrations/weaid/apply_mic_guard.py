"""Apply the microphone guard (weaid_mic_guard.py) to a WEBIG.AI checkout.

    python integrations/weaid/apply_mic_guard.py ~/Desktop/WEBIG.AI

1. Links weaid_mic_guard.py into WEBIG.AI as core/weaid_mic_guard.py.
2. Patches main.py's microphone task:
   - the input stream is opened with a 10 s deadline instead of blocking the
     whole assistant; if it is late, WeAid starts without it, says so, and
     connects the microphone when it does open;
   - every captured block is checked, and if the microphone delivers nothing
     but exact zeros for 20 s the user is told why and what to do.

Safe to run more than once. If an anchor is missing (WEBIG.AI's code changed),
nothing is written and the script exits with an error naming the patch.
"""

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
MARK = "WEAID MIC GUARD"

PATCHES = [
    ("open", "before",
     '            # Which microphone. resolve() returns None for "system default" and\n',
     '            from core import weaid_mic_guard as _weaid_mic\n'
     '            _weaid_mic.reset()\n'
     '            _weaid_open_raw = _open_mic\n'
     '\n'
     '            def _open_mic(dev):\n'
     '                return _weaid_mic.open_with_deadline(\n'
     '                    _weaid_open_raw, dev,\n'
     '                    on_late=lambda _s: _weaid_mic.announce_late(self.ui.write_log))\n'),
    ("observe", "before",
     '            if inputlock.held():\n                return\n            # ── Wake-word gate',
     '            _weaid_mic.observe(indata)\n'),
    ("watch", "after",
     '                print("[WeAid] 🎤 Mic stream open")\n',
     '                _weaid_mic.start_watch(self.ui.write_log,\n'
     '                                       _mic_name or _weaid_mic.default_input_name())\n'),
    ("slow", "after",
     '            print(f"[WeAid] ❌ Mic: {e}")\n',
     '            from core import weaid_mic_guard as _weaid_mic\n'
     '            if isinstance(e, _weaid_mic.MicUnavailable):\n'
     '                self.ui.write_log(_weaid_mic.SLOW_MESSAGE.format(\n'
     '                    seconds=_weaid_mic.OPEN_DEADLINE_S))\n'
     '                while True:      # keep the session; typed and phone input still work\n'
     '                    await asyncio.sleep(3600)\n'),
]


def main(argv):
    if len(argv) != 2:
        print(__doc__)
        return 2
    root = Path(argv[1]).expanduser().resolve()
    main_py = root / "main.py"
    text = main_py.read_text(encoding="utf-8")

    # Drop blocks from an earlier run first, so a changed patch replaces the old one.
    import re
    text, removed = re.subn(rf"[ \t]*# >>> {MARK} \w+\n.*?# <<< {MARK}\n", "", text, flags=re.S)
    todo = list(PATCHES)
    for name, _where, anchor, _insert in todo:
        if text.count(anchor) != 1:
            raise SystemExit(f"{main_py}: anchor for patch '{name}' not found exactly once; nothing written")
    for name, where, anchor, insert in todo:
        indent = insert[: len(insert) - len(insert.lstrip(" "))]
        block = f"{indent}# >>> {MARK} {name}\n{insert}{indent}# <<< {MARK}\n"
        text = text.replace(anchor, block + anchor if where == "before" else anchor + block)
    changed = text != main_py.read_text(encoding="utf-8")
    if changed:
        main_py.write_text(text, encoding="utf-8")

    link = root / "core" / "weaid_mic_guard.py"
    if link.is_symlink() or link.exists():
        link.unlink()
    link.symlink_to(HERE / "weaid_mic_guard.py")
    print("linked   core/weaid_mic_guard.py")
    print("main.py ", f"patched ({len(PATCHES)} places)" if changed else "already applied")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
