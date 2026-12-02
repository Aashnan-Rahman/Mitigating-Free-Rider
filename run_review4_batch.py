"""Supervisor for the separately registered review4 phase (2 Dec 2026).

review4 runs the unchanged review2 engine in three job types: 'engine' (ordinary
runs, here the deferred Fraboni settings), 'timing' (instrumented SPARC-FL) and
'cosine' (one-round cosine threshold). Registered review2/review3 plans and sources
are verified, never modified. Same launch, lock, manifest and status contract as
run_review3_batch.py, so the Windows recovery task and the ndag runner can drive it.
"""
import argparse
import hashlib
from pathlib import Path
import subprocess
import sys
import time

import psutil

import run_review2_batch as frozen
from atomic_io import atomic_write_json
from std_dagmm_recovery import exclusive_lock

ROOT = Path(__file__).resolve().parent
REGISTRATION = ROOT/'configs/review4_registration.json'
JOBS = {'engine', 'timing', 'cosine'}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check_registration(path):
    reg = frozen.read(REGISTRATION)
    if not reg:
        raise ValueError('review4 registration missing')
    relative = path.relative_to(ROOT).as_posix()
    if reg['plan_sha256'].get(relative) != sha(path):
        raise ValueError('Registered review4 plan changed: '+relative)
    for name, digest in reg['source_sha256'].items():
        if sha(ROOT/name) != digest:
            raise ValueError('review4 source changed: '+name)
    for registration in ('configs/review2_registration.json', 'configs/review3_registration.json'):
        for name, digest in frozen.read(ROOT/registration)['source_sha256'].items():
            if sha(ROOT/name) != digest:
                raise ValueError('Frozen source changed: '+name)


def validate(path, plan):
    from review2_config import ReviewConfig
    if plan.get('workflow') != 'review4' or plan.get('job') not in JOBS or not plan.get('experiments'):
        raise ValueError('Expected a nonempty review4 plan with a known job type')
    ids = [e['id'] for e in plan['experiments']]
    if len(set(ids)) != len(ids) or any(Path(i).name != i or i in {'.', '..'} for i in ids):
        raise ValueError('Unsafe or duplicate run names')
    for e in plan['experiments']:
        if e['variant'] not in {'paired', 'passive'}:
            raise ValueError('review4 uses the paired or passive engine variants only')
        ReviewConfig(**{**plan['defaults'], **e['config']}).validate()
    check_registration(path)


def horizon(plan, entry):
    return {**plan['defaults'], **entry['config']}['num_rounds']


def done(plan, batch, entry):
    output = batch/entry['id']
    if not frozen.complete(output, horizon(plan, entry)):
        return False
    extra = {'timing': 'timing_summary.json', 'cosine': 'cosine_threshold.json'}.get(plan['job'])
    return extra is None or (output/extra).is_file()


def worker(path, plan, batch, entry):
    check_registration(path)
    if plan['job'] == 'engine':
        return frozen.worker(plan, batch, entry)  # takes the worker lock itself
    output = batch/entry['id']
    output.mkdir(parents=True, exist_ok=True)
    with exclusive_lock(output/'.runtime/worker.lock'):
        import review4_jobs
        return (review4_jobs.timing_worker if plan['job'] == 'timing' else review4_jobs.cosine_worker)(plan, batch, entry)


def launch_requirement(dataset):
    settings = frozen.read(ROOT/'configs/review3_resources.json')
    value = float(settings['minimum_available_gib'].get(dataset, 1.0))
    return int(value*2**30), settings['poll_seconds']


def run(path):
    plan = frozen.read(path)
    validate(path, plan)
    batch = ROOT/plan.get('results_root', 'results')/plan['batch_name']
    batch.mkdir(parents=True, exist_ok=True)
    with exclusive_lock(batch/'.runtime/batch.lock'):
        reg = frozen.read(REGISTRATION)
        expected = dict(workflow='review4', job=plan['job'], plan=plan, experiments=plan['experiments'],
                        source_sha256=reg['source_sha256'])
        manifest = batch/'experiment_manifest.json'
        if manifest.exists() and frozen.read(manifest) != expected:
            raise ValueError('Manifest mismatch; refusing mixed evidence')
        atomic_write_json(manifest, expected)
        for entry in plan['experiments']:
            if done(plan, batch, entry):
                continue
            if (batch/'STOP_REQUESTED').exists():
                frozen.publish(plan, batch, state='stopped'); return
            requirement, poll = launch_requirement({**plan['defaults'], **entry['config']}['dataset'])
            while psutil.virtual_memory().available < requirement:
                frozen.publish(plan, batch, entry['id'], state='waiting_resources',
                               error=f'Waiting for {requirement/2**30:g} GiB available RAM before launch')
                if (batch/'STOP_REQUESTED').exists():
                    frozen.publish(plan, batch, state='stopped'); return
                time.sleep(poll)
            output = batch/entry['id']
            output.mkdir(parents=True, exist_ok=True)
            with (output/'console.log').open('a', encoding='utf-8') as log:
                child = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), '--plan', str(path),
                                          '--worker', entry['id']], cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
                while child.poll() is None:
                    frozen.publish(plan, batch, entry['id']); time.sleep(poll)
            if child.returncode or not done(plan, batch, entry):
                frozen.publish(plan, batch, entry['id'], state='recovering',
                               error=f'Worker exit {child.returncode}; retry from checkpoint, successors blocked')
                raise RuntimeError('Incomplete run '+entry['id'])
        if plan['job'] == 'engine':
            from analyze_review2_results import analyze
            analyze(batch)
        frozen.publish(plan, batch, state='completed')


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--plan', type=Path, required=True)
    p.add_argument('--worker')
    p.add_argument('--validate-only', action='store_true')
    args = p.parse_args()
    path = args.plan.resolve()
    plan = frozen.read(path)
    validate(path, plan)
    if args.validate_only:
        print(plan['batch_name'], plan['job'], len(plan['experiments']), 'validated')
    elif args.worker:
        worker(path, plan, ROOT/plan.get('results_root', 'results')/plan['batch_name'],
               next(e for e in plan['experiments'] if e['id'] == args.worker))
    else:
        run(path)
