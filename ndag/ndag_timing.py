"""Standalone segment-timing comparison for the ndag replication.

Runs the same two measurement scripts as run_timing_interlude.py
(run_v154_segment_timing.py and run_std_segment_timing.py) and writes the same
report, but without the Windows queue pause/restore steps, which only apply to
the original machine. No measurement or detector code is changed.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from atomic_io import atomic_write_json  # noqa: E402
from std_dagmm_recovery import exclusive_lock  # noqa: E402
import run_timing_interlude as interlude  # noqa: E402


def run(dataset: str, output: Path, rounds: int, seed: int) -> None:
    job = dict(dataset=dataset, rounds=rounds, seed=seed,
               output=output.relative_to(ROOT).as_posix(), machine='ndag')
    batch = output
    batch.mkdir(parents=True, exist_ok=True)
    with exclusive_lock(batch/'.runtime/interlude.lock'):
        manifest = dict(job=job, experiments=[dict(id='ours'), dict(id='std')])
        prior = interlude.read(batch/'experiment_manifest.json')
        if prior and prior != manifest:
            raise RuntimeError('Timing job changed; refusing mixed results')
        atomic_write_json(batch/'experiment_manifest.json', manifest)
        for name, script in [('ours', 'run_v154_segment_timing.py'), ('std', 'run_std_segment_timing.py')]:
            target = batch/name
            if interlude.done(target, rounds):
                continue
            target.mkdir(exist_ok=True)
            interlude.publish(job, batch, name)
            command = interlude.timing_command(job, script, target)
            with (target/'console.log').open('a', encoding='utf-8') as log:
                child = subprocess.Popen(command, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
                while child.poll() is None:
                    interlude.publish(job, batch, name)
                    time.sleep(5)
            if child.returncode or not interlude.done(target, rounds):
                message = f'{name} incomplete, exit {child.returncode}; see {target}/console.log'
                interlude.publish(job, batch, name, state='failed', error=message)
                raise RuntimeError(message)
        atomic_write_json(batch/'std/latest_results.json', dict(completed=True, latest_round=rounds))
        interlude.report(batch, job)
        interlude.publish(job, batch, state='completed')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dataset', choices=('mnist', 'cifar10'), required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--rounds', type=int, default=100)
    parser.add_argument('--seed', type=int, default=42)
    args = parser.parse_args()
    run(args.dataset, (ROOT/args.output).resolve(), args.rounds, args.seed)
