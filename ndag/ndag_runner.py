"""Three-lane queue runner for the ndag replication of the v15.4 study.

It launches the project's existing supervisors unchanged (run_review3_batch.py,
run_experiments.py, run_std_dagmm_batch.py) plus ndag/ndag_timing.py. Each
supervisor resumes its own batch from checkpoints, so this runner only decides
what to start and when:

* wait (once) until the AntiFlipper run on this PC has finished;
* an "exclusive" job runs alone, and nothing listed after it starts until it ends;
* otherwise up to `workers` jobs run, picked in list order, respecting "after";
* a crashed or interrupted job is retried from its checkpoint, up to MAX_ATTEMPTS.

Create ndag/state/STOP to stop launching new jobs (running jobs continue).
Safe to start repeatedly: a file lock keeps a single instance, and on restart it
re-adopts jobs that are still running.
"""
from __future__ import annotations

import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import time

import psutil

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
STATE_DIR = HERE/'state'
LOG_DIR = HERE/'logs'
STATE_FILE = STATE_DIR/'state.json'
SUMMARY_FILE = STATE_DIR/'summary.txt'
POLL_SECONDS = 30
RETRY_COOLDOWN_SECONDS = 600
MAX_ATTEMPTS = 6


TRACKER_FILE = ROOT/'TRACKER.md'
# Prior hours per 100-round run on one lane, from the Windows measurements
# (MNIST 1.1-1.25 h, CIFAR-10 2.5-2.8 h). Rescaled by what ndag actually takes.
PRIOR_HOURS = {'mnist': 1.2, 'cifar10': 2.7}
EVENTS: list[str] = []


def now() -> str:
    return time.strftime('%Y-%m-%d %H:%M:%S')


def log(message: str) -> None:
    line = f'[{now()}] {message}'
    EVENTS.append(line)
    del EVENTS[:-15]
    print(line, flush=True)


def read_json(path: Path, default=None):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {} if default is None else default


def write_json(path: Path, value) -> None:
    temporary = path.with_name(path.name+'.tmp')
    temporary.write_text(json.dumps(value, indent=2))
    os.replace(temporary, path)


def batch_dir(job: dict) -> Path:
    if job['kind'] == 'timing':
        return ROOT/job['output']
    plan = read_json(ROOT/job['plan'])
    root = plan.get('results_root', 'results')
    return (ROOT/root/plan['batch_name']).resolve()


def complete(job: dict) -> bool:
    status = read_json(batch_dir(job)/'experiment_status.json')
    experiments = status.get('experiments') or []
    if job['kind'] == 'timing':
        return status.get('state') == 'completed'
    if not experiments:
        return False
    if status.get('completed_experiments') == len(experiments):
        return True
    return all(e.get('state') == 'completed' for e in experiments)


def command(job: dict, python: str) -> list[str]:
    kind = job['kind']
    if kind == 'review':
        return [python, 'run_review3_batch.py', '--plan', job['plan']]
    if kind == 'native':
        return [python, 'run_std_dagmm_batch.py', '--plan', job['plan']]
    if kind == 'v15':
        batch = batch_dir(job)
        if (batch/'experiment_manifest.json').exists():
            return [python, 'run_experiments.py', '--resume-batch', str(batch.relative_to(ROOT)), '--stop-on-error']
        return [python, 'run_experiments.py', '--plan', job['plan'], '--stop-on-error']
    if kind == 'timing':
        return [python, 'ndag/ndag_timing.py', '--dataset', job['dataset'], '--output', job['output']]
    raise ValueError('Unknown job kind: '+kind)


def gate_open(gate: dict) -> bool:
    needles = gate.get('process_cmdline_contains', [])
    cwd_end = gate.get('process_cwd_endswith')
    for process in psutil.process_iter(['pid', 'cmdline']):
        try:
            cmd = process.info['cmdline'] or []
            if needles and all(n in cmd for n in needles):
                if not cwd_end or process.cwd().endswith(cwd_end):
                    return False
        except (psutil.AccessDenied, psutil.NoSuchProcess, psutil.ZombieProcess):
            continue
    return True


def alive(entry: dict) -> bool:
    pid = entry.get('pid')
    if not pid:
        return False
    try:
        process = psutil.Process(pid)
        return (abs(process.create_time()-entry.get('create_time', 0)) < 2
                and process.status() != psutil.STATUS_ZOMBIE)
    except psutil.NoSuchProcess:
        return False


def write_summary(queue: dict, state: dict) -> None:
    lines = [f'ndag runner summary, {now()}',
             f"gate passed: {state.get('gate_passed') or 'no (waiting for AntiFlipper run to finish)'}", '']
    for job in queue['jobs']:
        entry = state['jobs'].get(job['id'], {})
        status = read_json(batch_dir(job)/'experiment_status.json')
        experiments = status.get('experiments') or []
        progress = f"{status.get('completed_experiments', 0)}/{len(experiments) or '?'}"
        lines.append(f"{job['id']:<45} {entry.get('status', 'pending'):<9} runs {progress:<7} "
                     f"attempts {entry.get('attempts', 0)}  {entry.get('note', '')}")
    SUMMARY_FILE.write_text('\n'.join(lines)+'\n')


def run_datasets(job: dict) -> list[str]:
    """Dataset of every run in the job, used to estimate its length."""
    if job['kind'] == 'timing':
        return [job['dataset']]*2
    plan = read_json(ROOT/job['plan'])
    default = (plan.get('defaults') or {}).get('dataset', 'mnist')
    if plan.get('experiments'):
        return [(e.get('config') or {}).get('dataset', e.get('dataset', default)) for e in plan['experiments']]
    runs = []
    for stage in plan.get('stages', []):
        matrix = stage.get('matrix', {})
        count = 1
        for values in matrix.values():
            count *= len(values)
        datasets = matrix.get('dataset', [default])
        runs += [datasets[i % len(datasets)] for i in range(count)]
    return runs


def job_progress(job: dict) -> tuple[int, int, str]:
    """(completed runs, total runs, current-run note) for one job."""
    total = len(run_datasets(job))
    status = read_json(batch_dir(job)/'experiment_status.json')
    experiments = status.get('experiments') or []
    total = len(experiments) or total
    done = int(status.get('completed_experiments') or 0)
    note = ''
    current = status.get('current_experiment')
    for e in experiments:
        if e.get('id') == current:
            progress = e.get('progress') or {}
            if progress.get('round') is not None:
                note = f"{current}: round {progress.get('round')}/{progress.get('total_rounds', '?')}"
    return min(done, total), total, note


def remaining_hours(job: dict, done: int) -> float:
    datasets = run_datasets(job)
    return sum(PRIOR_HOURS.get(d, 1.2) for d in datasets[done:])


def speed_factor(queue: dict, state: dict) -> tuple[float, str]:
    """Observed ndag hours / prior hours over finished jobs (1.0 until measured)."""
    actual = prior = 0.0
    for job in queue['jobs']:
        entry = state['jobs'].get(job['id'], {})
        if entry.get('status') != 'done' or not entry.get('first_started_ts') or not entry.get('finished_ts'):
            continue
        actual += (entry['finished_ts']-entry['first_started_ts'])/3600
        prior += remaining_hours(job, 0)
    if prior < 1:
        return 1.0, 'not yet measured on ndag; based on Windows run lengths'
    return actual/prior, f'measured from {prior:.0f} prior-hours of finished jobs on ndag'


def write_tracker(queue: dict, state: dict) -> None:
    rows, total_runs, done_runs, left = [], 0, 0, 0.0
    exclusive_left = 0.0
    for job in queue['jobs']:
        entry = state['jobs'].get(job['id'], {})
        status = entry.get('status', 'pending')
        done, total, note = job_progress(job)
        if status == 'done':
            done = total
        total_runs += total; done_runs += done
        if status not in ('done', 'failed'):
            hours = remaining_hours(job, done)
            if job.get('exclusive'):
                exclusive_left += hours
            else:
                left += hours
        rows.append((job, status, done, total, note or entry.get('note', '')))
    factor, basis = speed_factor(queue, state)
    eta_hours = (left/queue['workers'] + exclusive_left)*factor
    eta_at = time.strftime('%d %b %Y, %H:%M', time.localtime(time.time()+eta_hours*3600))
    running = [r for r in rows if r[1] == 'running']
    lines = [
        '# SPARC-FL ndag re-run: tracker', '',
        f'Updated {now()} (ndag PC local time). This file is rewritten by `ndag/ndag_runner.py` every 30 s.', '',
        '## Summary', '',
        f"- Gate: {'open since '+state['gate_passed'] if state.get('gate_passed') else 'waiting for the AntiFlipper run on this PC to finish'}",
        f'- Runs finished: {done_runs} of {total_runs} ({100*done_runs/max(total_runs,1):.1f}%)',
        f'- Jobs: ' + ', '.join(f"{sum(r[1]==s for r in rows)} {s}" for s in ('done', 'running', 'retry', 'pending', 'failed')),
        f'- Approximate time left: {eta_hours/24:.1f} days ({eta_hours:.0f} h), finishing around {eta_at}.'
        + (' Counted from when the gate opens.' if not state.get('gate_passed') else ''),
        f'  Estimate basis: {basis} (speed factor {factor:.2f}). Power cuts or other users will add to it.', '',
        '## Running now', '']
    lines += [f"- `{r[0]['id']}`: run {r[2]+1} of {r[3]}{', '+r[4] if r[4] else ''}" for r in running] or ['- nothing']
    lines += ['', '## All jobs (in priority order)', '',
              '| # | Job | Status | Runs done |', '|---:|---|---|---|']
    lines += [f"| {i} | `{r[0]['id']}` | {r[1]}{' (exclusive)' if r[0].get('exclusive') else ''} | {r[2]}/{r[3]} |"
              for i, r in enumerate(rows, 1)]
    lines += ['', '## Recent events', '']
    lines += [f'- {e}' for e in EVENTS[-15:]] or ['- none yet']
    lines += ['', 'Results from this machine are a separate set: do not pool them with the Windows results.', '']
    temporary = TRACKER_FILE.with_name('.TRACKER.md.tmp')
    temporary.write_text('\n'.join(lines))
    os.replace(temporary, TRACKER_FILE)


def main() -> None:
    STATE_DIR.mkdir(exist_ok=True)
    LOG_DIR.mkdir(exist_ok=True)
    lock = (STATE_DIR/'runner.lock').open('a+')
    try:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return  # another runner instance is active
    queue = read_json(HERE/'ndag_queue.json')
    python = os.path.expanduser(queue['python'])
    env = {**os.environ, 'OMP_NUM_THREADS': str(queue['cpu_threads']),
           'MKL_NUM_THREADS': str(queue['cpu_threads']), 'PYTHONUNBUFFERED': '1'}
    state = read_json(STATE_FILE, {'jobs': {}})
    state.setdefault('jobs', {})
    EVENTS[:] = state.get('events', [])
    children: dict[str, subprocess.Popen] = {}

    def save() -> None:
        state['events'] = EVENTS[-15:]
        write_json(STATE_FILE, state)
        write_summary(queue, state)
        try:
            write_tracker(queue, state)
        except Exception as error:  # the tracker must never stop the queue
            print(f'[{now()}] tracker update failed: {error}', flush=True)
    log(f'runner started, pid {os.getpid()}')

    while True:
        jobs = queue['jobs']
        by_id = {j['id']: j for j in jobs}
        if not state.get('gate_passed'):
            if gate_open(queue.get('gate', {})):
                state['gate_passed'] = now()
                log('gate open: AntiFlipper run is no longer running')
            else:
                save()
                time.sleep(POLL_SECONDS*4)
                continue

        # Reap finished jobs (own children and adopted ones).
        for job in jobs:
            entry = state['jobs'].setdefault(job['id'], {'status': 'pending', 'attempts': 0})
            if entry['status'] != 'running':
                continue
            child = children.get(job['id'])
            finished = child.poll() is not None if child else not alive(entry)
            if not finished:
                continue
            code = child.returncode if child else None
            children.pop(job['id'], None)
            entry['finished'] = now(); entry['last_exit'] = code; entry.pop('pid', None)
            if complete(job):
                entry['status'] = 'done'; entry['note'] = ''; entry['finished_ts'] = time.time()
                log(f"done: {job['id']}")
            elif entry['attempts'] >= MAX_ATTEMPTS:
                entry['status'] = 'failed'; entry['note'] = f'gave up after {MAX_ATTEMPTS} attempts, exit {code}'
                log(f"FAILED: {job['id']} (exit {code})")
            else:
                entry['status'] = 'retry'; entry['retry_after'] = time.time()+RETRY_COOLDOWN_SECONDS
                entry['note'] = f'exit {code}, will resume from checkpoint'
                log(f"interrupted: {job['id']} exit {code}; retry in {RETRY_COOLDOWN_SECONDS}s")

        # Mark jobs already complete on disk (e.g. after a manual run).
        for job in jobs:
            entry = state['jobs'][job['id']]
            if entry['status'] in ('pending', 'retry') and complete(job):
                entry['status'] = 'done'

        running = [j for j in jobs if state['jobs'][j['id']]['status'] == 'running']
        stop = (STATE_DIR/'STOP').exists()
        launched = True
        while launched and not stop:
            launched = False
            running = [j for j in jobs if state['jobs'][j['id']]['status'] == 'running']
            if any(j.get('exclusive') for j in running) or len(running) >= queue['workers']:
                break
            for job in jobs:
                entry = state['jobs'][job['id']]
                if entry['status'] in ('done', 'failed', 'running'):
                    continue
                if job.get('exclusive'):
                    # Runs alone, and blocks everything listed after it until done.
                    if not running:
                        candidate = job
                    else:
                        break
                else:
                    candidate = job
                if entry['status'] == 'retry' and time.time() < entry.get('retry_after', 0):
                    if job.get('exclusive'):
                        break
                    continue
                deps = job.get('after', [])
                if any(state['jobs'].get(d, {}).get('status') == 'failed' for d in deps):
                    entry['status'] = 'failed'; entry['note'] = 'dependency failed'
                    continue
                if any(state['jobs'].get(d, {}).get('status') != 'done' for d in deps):
                    continue
                handle = (LOG_DIR/f"{job['id']}.log").open('a', encoding='utf-8')
                handle.write(f"\n===== {now()} attempt {entry['attempts']+1}: {' '.join(command(candidate, python))}\n")
                handle.flush()
                child = subprocess.Popen(command(candidate, python), cwd=ROOT, env=env, stdout=handle,
                                         stderr=subprocess.STDOUT, start_new_session=True)
                children[job['id']] = child
                entry.update(status='running', attempts=entry['attempts']+1, pid=child.pid,
                             create_time=psutil.Process(child.pid).create_time(), started=now(), note='')
                entry.setdefault('first_started_ts', time.time())
                log(f"start: {job['id']} (attempt {entry['attempts']}, pid {child.pid})")
                launched = True
                break

        save()
        if all(state['jobs'][j['id']]['status'] in ('done', 'failed') for j in jobs):
            log('queue finished')
            return
        time.sleep(POLL_SECONDS)


if __name__ == '__main__':
    main()
