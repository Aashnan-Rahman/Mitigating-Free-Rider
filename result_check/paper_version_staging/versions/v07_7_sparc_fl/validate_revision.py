"""Validate the v7.7 build, the frozen protocol and the exported evidence.

Set SPARC_EXPERIMENT_ROOT to the experiment checkout (branch v15.4-completed-study).
Checks: registered sources and plans are byte-identical; earlier paper versions
are preserved; logs have no overfull boxes or undefined references; the
self-contained export has the same page count and no external dependencies;
every input hashed in generated/v77/provenance.json is unchanged; the main paper
has no queue, progress or seed wording and names the two configurations only as
SPARC-FL and SPARC-FL-C; reader-facing text has no semicolons (prose_check.py);
and every PDF link target comes from refs.bib or the repository URL.
"""
from pathlib import Path
import csv, hashlib, json, re, subprocess, html, os

HERE = Path(__file__).resolve().parent; ROOT = HERE.parents[3]
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def text(p): return p.read_text(encoding='utf-8-sig', errors='replace')
EXP = Path(os.environ.get('SPARC_EXPERIMENT_ROOT', ROOT.parent / 'Mitigating-Free-Rider'))

# Frozen protocol: registered sources and plans.
registered = {}
for reg in ['review2_registration.json', 'review3_registration.json']:
    r = json.loads(text(EXP / 'configs' / reg))
    for field in ['source_sha256', 'plan_sha256']:
        for p, h in r.get(field, {}).items():
            assert sha(EXP / p) == h, (reg, p)
            registered[p] = h

# Earlier versions: v7.1/v7.2 must match HEAD; v7.3/v7.4 hashes are recorded.
preserved = {}
for version, stem in [('v07_1_methodology_redesign', 'paper_v7_1'), ('v07_2_review_revision', 'paper_v7_2')]:
    for name in [stem + '.tex', stem + '.pdf', stem + '_all_in_one.tex', stem + '_all_in_one.pdf', 'refs.bib']:
        p = HERE.parent / version / name; rel = p.relative_to(ROOT)
        assert not subprocess.check_output(['git', 'diff', '--name-only', 'HEAD', '--', str(rel)], cwd=ROOT), rel
        preserved[str(rel)] = sha(p)
for version, names in [('v07_3_saudi_review', ['paper_v7_3.tex', 'paper_v7_3.pdf', 'refs.bib']),
                       ('v07_4_sparc_fl', ['paper_v7_4.tex', 'paper_v7_4.pdf', 'response_to_reviewer.tex', 'refs.bib']),
                       ('v07_5_sparc_fl', ['paper_v7_5.tex', 'paper_v7_5.pdf', 'response_to_reviewer.tex', 'refs.bib']),
                       ('v07_6_sparc_fl', ['paper_v7_6.tex', 'paper_v7_6.pdf', 'refs.bib'])]:
    for name in names:
        p = HERE.parent / version / name; preserved[str(p.relative_to(ROOT))] = sha(p)

# Build logs, page counts and the self-contained export.
pages = {}; outputs = {}
for stem, build in [('paper_v7_7', 'build'), ('paper_v7_7_supplement', 'build'),
                    ('paper_v7_7_all_in_one', 'build/isolated'), ('response_to_reviewer', 'build')]:
    log = text(HERE / build / (stem + '.log'))
    assert not re.search(r'Overfull|Float too large|undefined references|Citation .* undefined|multiply defined|^!', log, re.M), stem
    info = subprocess.check_output(['pdfinfo', str(HERE / (stem + '.pdf'))], text=True)
    pages[stem] = int(re.search(r'^Pages:\s*(\d+)', info, re.M)[1]); outputs[stem + '.pdf'] = sha(HERE / (stem + '.pdf'))
assert pages['paper_v7_7'] == pages['paper_v7_7_all_in_one'], pages
source = text(HERE / 'paper_v7_7.tex'); export = text(HERE / 'paper_v7_7_all_in_one.tex')
assert not re.search(r'\\(?:input|include|includegraphics|bibliography)\s*\{', export)

# Citations, equations and abstract length.
cited = set()
for group in re.findall(r'\\cite\{([^}]+)\}', source):
    cited.update(k.strip() for k in group.split(','))
aux = text(HERE / 'build/paper_v7_7.aux')
assert len(set(re.findall(r'\\bibcite\{([^}]+)\}', aux))) == len(cited), (len(cited),)
for label in re.findall(r'\\label\{(eq:[^}]+)\}', source):
    assert re.search(r'\\(?:eqref|ref)\{' + re.escape(label) + r'\}', source), label
abstract = re.search(r'\\begin\{abstract\}(.*?)\\end\{abstract\}', source, re.S)[1]
words = len(re.findall(r'\b[A-Za-z0-9]+(?:[-][A-Za-z0-9]+)*\b', re.sub(r'\\[A-Za-z]+', '', abstract)))
assert 150 <= words <= 250, words
assert ';' not in abstract, 'semicolon in the abstract'

# Evidence: the v7.7 inputs are unchanged since the tables were generated.
prov = json.loads(text(HERE / 'generated/v77/provenance.json'))
changed = []
for item in prov['inputs']:
    p = Path(item['path'])
    if ' (' in item['path']: continue  # in-folder v7.4 table recorded by description
    full = p if p.is_absolute() else EXP / p
    if not full.exists(): full = HERE / p
    if sha(full) != item['sha256']: changed.append(item['path'])
assert not changed, changed[:5]
with (HERE / 'generated/v77/runs.csv').open(newline='', encoding='utf-8') as h: runs = list(csv.DictReader(h))
with (HERE / 'generated/saudi/completed_runs.csv').open(newline='', encoding='utf-8') as h: earlier = list(csv.DictReader(h))

# Wording: no queue or progress language, and runs are described by repetition, not by seed value.
for word in ['BaitFL', 'queued', 'in progress', 'pending', 'snapshot', 'trap-based', 'still running', 'single-seed',
             '3,360', 'best any detector', 'perfect detector', 'authorizes nothing', 'misconduct', 'machinery']:
    assert word not in source, word
assert not re.search(r'\bseeds?\b', source, re.I), 'seed wording in the main paper'
# No semicolons in prose, captions or table notes (plot code excluded), see prose_check.py.
subprocess.run([os.sys.executable, '-I', str(HERE / 'prose_check.py')], check=True)
# One name per configuration: SPARC-FL (ordinary rounds) and SPARC-FL-C (challenges).
for term in ['ordinary dispatch', 'challenge dispatch', 'main grid', 'main-grid']:
    assert term not in source.lower(), term

# Links.
subprocess.run(['pdftohtml', '-xml', '-i', '-hidden', str(HERE / 'paper_v7_7.pdf'), str(HERE / 'build/links.xml')],
               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
links = set(html.unescape(u) for u in re.findall(r'href="(https?[^\"]+)"', text(HERE / 'build/links.xml')))
bib = text(HERE / 'refs.bib'); allowed = set(re.findall(r'url\s*=\s*\{([^}]+)\}', bib))
allowed.add('https://github.com/Aashnan-Rahman/Mitigating-Free-Rider')
unexpected = links - allowed
assert not unexpected, unexpected
for u in ['https://doi.org/10.1016/j.ins.2024.120527','https://arxiv.org/abs/2604.04611v3', 'https://doi.org/10.1109/TON.2026.3668944',
          'https://doi.org/10.1109/ICPADS63350.2024.00034']:
    assert u in links, u

result = dict(date=prov['cutoff_utc'][:10], version='7.7', method='SPARC-FL', pages=pages, references=len(cited),
              abstract_words=words, evidence_cutoff_utc=prov['cutoff_utc'], v77_runs_used=len(runs),
              earlier_review_runs=len(earlier), v77_inputs_verified=len(prov['inputs']),
              registered_files_preserved=len(registered), previous_files_preserved=preserved, pdf_sha256=outputs,
              external_link_targets_checked=len(links), unexpected_link_targets=sorted(unexpected))
(HERE / 'VALIDATION.json').write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
print(json.dumps({k: v for k, v in result.items() if k not in ['previous_files_preserved', 'pdf_sha256']}, indent=2))
