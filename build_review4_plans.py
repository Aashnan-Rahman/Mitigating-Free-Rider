"""Write and register the review4 phase (2 Dec 2026): SPARC-FL timing, cosine threshold, deferred Fraboni runs.

Run once. Refuses to overwrite an existing registration, so the plans are fixed before
any review4 outcome exists. Detector settings are copied from registered plans unchanged.
"""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CONFIGS = ROOT/'configs'


def read(name):
    return json.loads((CONFIGS/name).read_text(encoding='utf-8-sig'))


def write(name, value):
    path = CONFIGS/name
    if path.exists():
        raise SystemExit(f'{name} exists; review4 is already registered')
    path.write_text(json.dumps(value, indent=1)+'\n', encoding='utf-8', newline='\n')
    return path


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


passive = read('review2_03_passive_seed42.json')
published = read('review2_05_published_attacks_seed42.json')
settings = [(d, s, a) for d in ('mnist', 'cifar10') for s in ('iid', 'noniid') for a in ('FR1', 'FR2', 'FR3', 'FR4')]

timing = dict(workflow='review4', job='timing', batch_name='review4_01_sparcfl_timing_seed42', results_root='results',
    description='Instrumented SPARC-FL (ordinary rounds, review2 engine variant passive), the counterpart of the '
                'trap-version timing runs: non-IID, FR3, 40% free riders, 100 rounds. Runs alone in the sequential queue.',
    defaults=passive['defaults'],
    experiments=[dict(id=f'timing_{d}_noniid_FR3_fr40_seed42', variant='passive',
                      config=dict(dataset=d, distribution='noniid', free_rider_pct=.4, attack_type='FR3', seed=42),
                      reference_batch='review2_03_passive_seed42', reference_run=f'passive_{d}_noniid_FR3_fr40_seed42')
                 for d in ('mnist', 'cifar10')])

cosine = dict(workflow='review4', job='cosine', batch_name='review4_02_cosine_threshold_seed42', results_root='results',
    description='One-round cosine threshold requested by the reviewer (M3): SPARC-FL runs to round 20 in the 16 '
                'settings of review2_03 at 40%; cosine to the mean (primary) and coordinate-wise median (secondary) '
                'update, lower-tail median/MAD at alpha 0.01, the registered norm-MAD rule on the same responses. '
                'Runs stop at round 30, the shortest horizon the v15 configuration accepts.',
    defaults={**passive['defaults'], 'num_rounds': 30},
    experiments=[dict(id=f'cosine_{d}_{s}_{a}_fr40_seed42', variant='passive',
                      config=dict(dataset=d, distribution=s, free_rider_pct=.4, attack_type=a, seed=42))
                 for d, s, a in settings])

done = {e['id'] for e in published['experiments']
        if json.loads((ROOT/'results'/published['batch_name']/e['id']/'latest_results.json').read_text()
                      if (ROOT/'results'/published['batch_name']/e['id']/'latest_results.json').exists() else '{}').get('completed')}
fraboni_entries = [e for e in published['experiments'] if e['config']['attack_type'] == 'FraboniDecay' and e['id'] not in done]
assert len(fraboni_entries) == 6, [e['id'] for e in fraboni_entries]
fraboni = dict(workflow='review4', job='engine', batch_name='review4_03_fraboni_remaining_seed42', results_root='results',
    description='The six Fraboni settings of review2_05 not yet run (that phase is blocked by its Zhu 40% run). '
                'Same plan defaults and entries, unchanged trap-version engine, new batch directory.',
    defaults=published['defaults'], experiments=fraboni_entries)

paths = [write('review4_01_sparcfl_timing_seed42.json', timing),
         write('review4_02_cosine_threshold_seed42.json', cosine),
         write('review4_03_fraboni_remaining_seed42.json', fraboni)]

sources = ['run_review4_batch.py', 'review4_jobs.py', 'segment_timing_review2.py', 'segment_timing.py',
           'build_review4_plans.py', 'review3_analysis.py']
write('review4_registration.json', dict(created_utc=datetime.now(timezone.utc).isoformat(),
    purpose='Items the v7.7 response letter states will be reported in the next version: instrumented SPARC-FL '
            'timing, a cosine threshold, and the deferred Fraboni settings.',
    outcomes_available_at_registration='none of review4',
    cosine_rule='see review4_jobs.COSINE_RULE',
    plan_sha256={p.relative_to(ROOT).as_posix(): sha(p) for p in paths},
    source_sha256={name: sha(ROOT/name) for name in sources}))

queue = read('review3_priority_queue_amended_20261125.json')
queue = {**queue, 'description': '2 Dec 2026: the 25 Nov queue followed by the review4 phase (SPARC-FL timing, '
         'cosine threshold, deferred Fraboni settings), which starts after the held-out repetitions.',
         'derived_from': 'configs/review3_priority_queue_amended_20261125.json',
         'plans': queue['plans']+[p.relative_to(ROOT).as_posix() for p in paths]}
write('review4_queue_20261202.json', queue)
print('registered', [p.name for p in paths])
