#!/usr/bin/env python
"""Extract translatable strings (templates + Python) into locale/<lang>/LC_MESSAGES/django.po and compile django.mo.

Usage (from the `main/` folder):
    python tools/build_locale.py            # update .po with any NEW strings, keep existing translations, compile .mo
    python tools/build_locale.py --missing  # also list strings that still have no Nepali translation
Edit locale/ne/LC_MESSAGES/django.po (any editor / Poedit), then run this script again to rebuild the .mo file.
Needs only `pip install polib` (no GNU gettext).
"""
import ast
import glob
import os
import re
import sys

import polib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LANG = "ne"
PO = os.path.join(ROOT, "locale", LANG, "LC_MESSAGES", "django.po")
MO = PO[:-3] + ".mo"
FUNCS = {"gettext", "gettext_lazy", "gettext_noop", "T", "_"}
PLURALS = {}  # singular msgid -> plural msgid (from {% blocktrans count %})


def unq(s):
    return s[1:-1].replace("\\'", "'").replace('\\"', '"')


def template_strings():
    found = {}
    trans = re.compile(r"""\{%\s*trans\s+(?:"((?:[^"\\]|\\.)*)"|'((?:[^'\\]|\\.)*)')""")
    block = re.compile(r"\{%\s*blocktrans(?:late)?\b([^%]*)%\}(.*?)\{%\s*endblocktrans(?:late)?\s*%\}", re.S)
    for f in glob.glob(os.path.join(ROOT, "templates", "**", "*.*"), recursive=True):
        if not f.endswith((".html", ".txt")):
            continue
        s = open(f, encoding="utf-8").read()
        rel = os.path.relpath(f, ROOT)
        for m in trans.finditer(s):
            found.setdefault(m.group(1) if m.group(1) is not None else m.group(2), rel)
        for m in block.finditer(s):
            body = m.group(2)
            def var(mm):
                return "%(" + mm.group(1).strip().split("|")[0].split(".")[-1] + ")s"
            parts = re.split(r"\{%\s*plural\s*%\}", body)
            texts = [" ".join(re.sub(r"\{\{\s*(.*?)\s*\}\}", var, p).split()) for p in parts]
            found.setdefault(texts[0], rel)
            if len(texts) > 1:
                PLURALS[texts[0]] = texts[1]
    return found


def python_strings():
    found = {}
    for f in glob.glob(os.path.join(ROOT, "pyapp", "**", "*.py"), recursive=True):
        if "/migrations/" in f or "/tests/" in f:
            continue
        tree = ast.parse(open(f, encoding="utf-8").read())
        for n in ast.walk(tree):
            if isinstance(n, ast.Call):
                name = n.func.id if isinstance(n.func, ast.Name) else getattr(n.func, "attr", "")
                if name in FUNCS and n.args and isinstance(n.args[0], ast.Constant) and isinstance(n.args[0].value, str):
                    found.setdefault(n.args[0].value, os.path.relpath(f, ROOT))
    return found


def main():
    po = polib.pofile(PO) if os.path.exists(PO) else polib.POFile()
    if not os.path.exists(PO):
        po.metadata = {"Project-Id-Version": "GBMS", "Language": LANG, "MIME-Version": "1.0", "Content-Type": "text/plain; charset=UTF-8",
                       "Content-Transfer-Encoding": "8bit", "Plural-Forms": "nplurals=2; plural=(n != 1);"}
    allstr = {**template_strings(), **python_strings()}
    for e in list(po):  # drop strings that no longer exist in the code (or gained a plural form)
        if e.msgid not in allstr or (e.msgid in PLURALS and not e.msgid_plural):
            po.remove(e)
    have = {e.msgid for e in po}
    new = 0
    for msgid, where in sorted(allstr.items()):
        if msgid and msgid not in have:
            plural = PLURALS.get(msgid)
            kw = {"msgid_plural": plural, "msgstr_plural": {0: "", 1: ""}} if plural else {"msgstr": ""}
            po.append(polib.POEntry(msgid=msgid, occurrences=[(where, "")], **kw))
            new += 1
    os.makedirs(os.path.dirname(PO), exist_ok=True)
    po.save(PO)
    po.save_as_mofile(MO)
    todo = [e for e in po if not (e.msgstr or any(e.msgstr_plural.values()))]
    print(f"{len(po)} strings ({new} new). Translated: {len(po) - len(todo)}. Missing: {len(todo)}. Wrote {os.path.relpath(MO, ROOT)}")
    if "--missing" in sys.argv:
        for e in todo:
            print("  -", e.msgid)


if __name__ == "__main__":
    main()
