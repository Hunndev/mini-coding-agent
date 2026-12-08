"""Rebrand a Mark-LVIII checkout as WEBIG.AI / WeAid.

    python integrations/weaid/rebrand.py ~/Desktop/WEBIG.AI

Replaces, in every tracked text file:
    J.A.R.V.I.S            -> W.E.A.I.D
    Mark LVIII / Mark-LVIII / MARK LVIII / Mark 58 ...  -> WEBIG.AI
    JARVIS, Jarvis         -> WeAid
    jarvis                 -> weaid   (identifiers, file paths, bundle ids)
and renames files whose names contain "jarvis".

Left as they are, on purpose:
    LICENSE                the original copyright and CC BY-NC 4.0 notice must
                           be kept (attribution is a condition of the license)
    hey_jarvis             the name of openWakeWord's pre-trained model; the
                           wake word only works with the real model name
    github.com/FatihMakes/Mark-LVIII
                           the real source address
    models/, binaries      not text

Writes NOTICE-WEBIG.AI.md stating that this is a modified version, as CC BY-NC
4.0 requires. Safe to run more than once.
"""

import re
import subprocess
import sys
from pathlib import Path

PROTECT = [
    "hey_jarvis",
    "github.com/FatihMakes/Mark-LVIII",
]

# Order matters: the most specific patterns first.
REPLACEMENTS = [
    (re.compile(r"J\.A\.R\.V\.I\.S"), "W.E.A.I.D"),
    (re.compile(r"MARK LVIII \(58\)"), "WEBIG.AI"),
    (re.compile(r"\b(?:Mark|MARK)[-_ ]LVIII\b"), "WEBIG.AI"),
    (re.compile(r"\b(?:Mark|MARK)[- ]?58\b"), "WEBIG.AI"),
    (re.compile(r"JARVIS"), "WeAid"),
    (re.compile(r"Jarvis"), "WeAid"),
    (re.compile(r"jarvis"), "weaid"),
]

SKIP_FILES = {"LICENSE"}
SKIP_DIRS = ("models/",)

NOTICE = """# WEBIG.AI — notice

WEBIG.AI (assistant name: WeAid) is a **modified version** of
[Mark-LVIII](https://github.com/FatihMakes/Mark-LVIII) by **FatihMakes**,
licensed under the Creative Commons Attribution-NonCommercial 4.0
International License (CC BY-NC 4.0). Commercial use is not permitted.
The original license text is in `LICENSE`, unchanged.

Changes made: the product and assistant names were replaced
(Mark-LVIII / Mark 58 -> WEBIG.AI, JARVIS -> WeAid, J.A.R.V.I.S -> W.E.A.I.D)
by `integrations/weaid/rebrand.py` from the mini-coding-agent repository.
The wake word model (`hey_jarvis`, from openWakeWord) is unchanged.
"""


def tracked_files(root):
    out = subprocess.run(["git", "-C", str(root), "ls-files", "-z"],
                         capture_output=True, check=True).stdout
    return [p for p in out.decode().split("\0") if p]


def rebrand_text(text):
    holders = {}
    for i, token in enumerate(PROTECT):
        key = f"\x00PROTECT{i}\x00"
        holders[key] = token
        text = text.replace(token, key)
    total = 0
    for pattern, new in REPLACEMENTS:
        text, n = pattern.subn(new, text)
        total += n
    for key, token in holders.items():
        text = text.replace(key, token)
    return text, total


def main(argv):
    if len(argv) != 2:
        print(__doc__)
        return 2
    root = Path(argv[1]).expanduser().resolve()
    changed_files = replaced = 0
    files = tracked_files(root)
    for rel in files:
        if rel in SKIP_FILES or rel.startswith(SKIP_DIRS):
            continue
        path = root / rel
        if not path.is_file() or path.is_symlink():
            continue
        data = path.read_bytes()
        if b"\0" in data[:8192]:
            continue  # binary
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            continue
        new, n = rebrand_text(text)
        if n:
            path.write_text(new, encoding="utf-8")
            changed_files += 1
            replaced += n

    renamed = []
    for rel in files:
        name = Path(rel).name
        if "jarvis" in name.lower() and (root / rel).exists():
            new_name = re.sub("jarvis", "weaid", name, flags=re.IGNORECASE)
            target = (root / rel).with_name(new_name)
            subprocess.run(["git", "-C", str(root), "mv", "-f", rel, str(target.relative_to(root))], check=True)
            renamed.append(f"{rel} -> {target.relative_to(root)}")

    (root / "NOTICE-WEBIG.AI.md").write_text(NOTICE, encoding="utf-8")
    print(f"rebranded {replaced} occurrences in {changed_files} files")
    for line in renamed:
        print("renamed", line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
