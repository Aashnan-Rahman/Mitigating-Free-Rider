"""Report semicolons and seed wording in reader-facing text of the v7.7 paper.

Reader-facing text is the prose of paper_v7_7.tex and paper_v7_7_supplement.tex
(outside comments, math and TikZ/pgfplots code) and the captions and notes of
every file they \\input. Plot code is ignored, because ';' ends TikZ commands.
Exit status 1 if anything is found, so validate_revision.py can call it.
"""
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent


def strip(text):
    text = re.sub(r'(?<!\\)%.*', '', text)                                   # comments
    text = re.sub(r'\\begin\{tikzpicture\}.*?\\end\{tikzpicture\}', ' ', text, flags=re.S)
    text = re.sub(r'\\begin\{(equation|align)\*?\}.*?\\end\{\1\*?\}', ' ', text, flags=re.S)
    text = re.sub(r'\$\$.*?\$\$|\$[^$]*\$', ' ', text, flags=re.S)           # inline math
    return text


def balanced(text, start):
    """Return the brace group that opens at text[start] == '{'."""
    depth = 0
    for i in range(start, len(text)):
        if text[i] == '{': depth += 1
        elif text[i] == '}':
            depth -= 1
            if depth == 0: return text[start + 1:i]
    return text[start + 1:]


def notes(text):
    """Captions and parbox notes of a generated float."""
    out = []
    for m in re.finditer(r'\\caption\{', text):
        out.append(balanced(text, m.end() - 1))
    for m in re.finditer(r'\\parbox(?:\[[^\]]*\])?\{[^}]*\}\{', text):
        out.append(balanced(text, m.end() - 1))
    return out


problems = []
for name in ['paper_v7_7.tex', 'paper_v7_7_supplement.tex']:
    src = (HERE / name).read_text(encoding='utf-8')
    body = strip(src)
    for i, line in enumerate(body.splitlines(), 1):
        if ';' in line: problems.append(f'{name}: semicolon: {line.strip()[:100]}')
    if name == 'paper_v7_7.tex' and re.search(r'\bseeds?\b', body, re.I):
        problems.append(f'{name}: seed wording')
    for inc in sorted(set(re.findall(r'\\input\{([^}]+)\}', src))):
        p = HERE / inc
        if not p.exists(): p = HERE / (inc + '.tex')
        if not p.exists() or inc.endswith('numbers.tex') or 'summary' in inc: continue
        for note in notes(re.sub(r'(?<!\\)%.*', '', p.read_text(encoding='utf-8'))):
            clean = strip(note)
            if ';' in clean: problems.append(f'{inc}: semicolon in caption/note: {clean.strip()[:100]}')
            if name == 'paper_v7_7.tex' and re.search(r'\bseeds?\b', clean, re.I):
                problems.append(f'{inc}: seed wording in caption/note')

print('\n'.join(problems) if problems else 'no semicolons or seed wording in reader-facing text')
sys.exit(1 if problems else 0)
