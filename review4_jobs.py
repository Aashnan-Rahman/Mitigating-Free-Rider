"""Review4 job types run on the unchanged review2 engine (SPARC-FL = variant 'passive').

timing_worker: instrumented 100-round SPARC-FL run (segment_timing_review2), the
    counterpart of the trap-version timing runs in results/*_segment_timing_20261103.
cosine_worker: SPARC-FL run to round 20 that keeps that round's update vectors in
    memory and applies a pre-declared one-round cosine threshold, label-free, next to
    the registered median/MAD norm threshold on the same responses.

Both add code to the engine only through an AST transform at load time. No canonical
source file is modified, and ground-truth labels are used only after flags are fixed.
"""
from __future__ import annotations

import ast
import hashlib
import json
import math
from pathlib import Path

import torch

from atomic_io import atomic_write_json

ROOT = Path(__file__).resolve().parent

# Pre-declared cosine rule (fixed before any review4 outcome exists).
COSINE_RULE = dict(
    round=20,
    references=dict(primary='mean of all round-20 updates', secondary='coordinate-wise median of all round-20 updates'),
    zero_update='an all-zero update has no direction and is assigned cosine 0',
    flag='lower-tail robust z of cosine, median/MAD with normal consistency, nominal alpha 0.01 (the registered norm-MAD rule)',
    endpoint='round-20 observational flags, not permanent removals',
    labels='used only after flags are computed, for evaluation')


def _config(plan, batch, entry):
    from review2_config import ReviewConfig
    return ReviewConfig(**{**plan['defaults'], **entry['config'], 'output_dir': str(batch), 'run_name': entry['id']})


def _resume_from_rows(output, completed):
    candidates = []
    for path in output.glob('checkpoint_round_*.pt'):
        index = int(path.stem.removeprefix('checkpoint_round_'))
        if index <= completed:
            candidates.append((index, path))
    if not candidates:
        raise RuntimeError('Timings exist but no matching durable checkpoint; refusing a mixed replay')
    return max(candidates)


def timing_worker(plan, batch, entry):
    from run_review2_batch import complete
    from segment_timing import RoundTimer, read_rows
    from segment_timing_review2 import instrumented_engine
    output = batch/entry['id']
    output.mkdir(parents=True, exist_ok=True)
    cfg = _config(plan, batch, entry)
    rows = read_rows(output/'round_timings.csv')
    finished = complete(output, cfg.num_rounds) and len(rows) == cfg.num_rounds
    completed = int(rows[-1]['round']) if rows else 0
    if not finished and completed:
        completed, checkpoint = _resume_from_rows(output, completed)
        cfg.resume_checkpoint = str(checkpoint)
    timer = RoundTimer(output/'round_timings.csv', completed)
    engine, provenance = instrumented_engine(timer)
    provenance['settings'] = {k: v for k, v in cfg.to_dict().items() if k != 'resume_checkpoint'}
    provenance['variant'] = entry['variant']
    path = output/'timing_protocol.json'
    if path.is_file() and json.loads(path.read_text()) != provenance:
        raise RuntimeError('Instrumentation or settings changed; use a new output')
    atomic_write_json(path, provenance)
    if not finished:
        engine(cfg, variant=entry['variant'])
    rows = read_rows(output/'round_timings.csv')
    if [int(r['round']) for r in rows] != list(range(1, cfg.num_rounds+1)):
        raise RuntimeError('Missing measured timing rounds')
    checking = [sum(float(r[k]) for k in ('trap_generation_seconds', 'scheduling_seconds', 'model_preparation_seconds',
                                          'feature_seconds', 'decision_seconds')) for r in rows]
    aggregation = [float(r['aggregation_seconds']) for r in rows]
    mean = lambda values: sum(values)/len(values)
    run = json.loads((output/'run_config.json').read_text())
    reference = ROOT/'results'/entry['reference_batch']/entry['reference_run']/'run_config.json'
    ref = json.loads(reference.read_text()) if reference.is_file() else {}
    keys = ('removed_free_riders', 'removed_honest_clients', 'final_global_accuracy')
    atomic_write_json(output/'timing_summary.json', dict(state='completed', completed_rounds=len(rows),
        checking_mean_ms=1000*mean(checking), aggregation_mean_ms=1000*mean(aggregation),
        checking_fraction_of_checking_plus_aggregation=mean(checking)/(mean(checking)+mean(aggregation)),
        setup_seconds=timer.setup_seconds, instrumentation_publication_seconds_this_invocation=timer.publication_seconds,
        outcome={k: run.get(k) for k in keys},
        reference_run=str(reference.relative_to(ROOT)) if ref else None,
        outcome_matches_reference=({k: run.get(k) == ref.get(k) for k in keys} if ref else None),
        measured=True, protocol=provenance))


class _Capture:
    def __init__(self, round_index, output):
        self.round, self.output, self.deltas = round_index, output, {}

    def add(self, client, delta):
        self.deltas[client] = delta.detach().cpu().clone()

    def finish(self, truth):
        from analyze_review2_results import mad_flags
        from review3_analysis import auc
        clients = sorted(self.deltas)
        matrix = torch.stack([self.deltas[c] for c in clients]).double()
        norms = matrix.norm(dim=1)

        def cosines(reference):
            denominator = norms*reference.norm()
            values = (matrix @ reference)/denominator.clamp_min(1e-300)
            return {c: (0.0 if float(norms[i]) == 0 or float(reference.norm()) == 0 else float(values[i]))
                    for i, c in enumerate(clients)}

        scores = dict(mean=cosines(matrix.mean(dim=0)), median=cosines(matrix.median(dim=0).values))
        norm_values = {c: float(norms[i]) for i, c in enumerate(clients)}
        if not all(math.isfinite(v) for s in scores.values() for v in s.values()):
            raise ValueError('Nonfinite cosine')
        rules = {f'cosine_{name}': mad_flags(values) for name, values in scores.items()}
        rules['norm_mad'] = mad_flags(norm_values)
        # Labels enter only here, after every flag set is fixed.
        labels = {c: int(c in truth) for c in clients}
        evaluation = {}
        for name, flags in rules.items():
            tp = sum(labels[c] for c in flags); fp = len(flags)-tp; fn = sum(labels.values())-tp
            values = scores[name.removeprefix('cosine_')] if name.startswith('cosine_') else norm_values
            evaluation[name] = dict(flagged=len(flags), tp=tp, fp=fp, fn=fn,
                precision=tp/(tp+fp) if tp+fp else None, recall=tp/(tp+fn) if tp+fn else None,
                auroc_lower_is_suspicious=auc([-values[c] for c in clients], [labels[c] for c in clients]))
        atomic_write_json(self.output/'cosine_threshold.json', dict(rule=COSINE_RULE, round=self.round,
            clients=len(clients), evaluation=evaluation,
            per_client=[dict(client_id=c, cosine_mean=scores['mean'][c], cosine_median=scores['median'][c],
                             delta_norm=norm_values[c], flagged={k: int(c in v) for k, v in rules.items()},
                             is_free_rider=labels[c]) for c in clients]))
        self.deltas = {}


def _cosine_engine(capture):
    import train_review2 as engine
    path = Path(engine.__file__)
    tree = ast.parse(path.read_text(encoding='utf-8'))
    function = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'run_experiment')
    loop = next(n for n in function.body if isinstance(n, ast.For)
                and isinstance(n.target, ast.Name) and n.target.id == 'round_index')
    client_loop = next(n for n in loop.body if isinstance(n, ast.For) and ast.unparse(n.target) == 'c')
    position = next(i for i, n in enumerate(client_loop.body)
                    if isinstance(n, ast.Assign) and ast.unparse(n) == 'delta = flatten_delta(returned, sent)')
    client_loop.body.insert(position+1, ast.parse('if round_index == _capture.round:\n    _capture.add(c, delta)').body[0])
    after = loop.body.index(client_loop)+1
    loop.body.insert(after, ast.parse('if round_index == _capture.round:\n    _capture.finish(truth)').body[0])
    module = ast.Module(body=[function], type_ignores=[])
    ast.fix_missing_locations(module)
    namespace = dict(engine.__dict__)
    namespace['_capture'] = capture
    exec(compile(module, str(path), 'exec'), namespace)
    return namespace['run_experiment'], dict(engine_source_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        transformed_function_sha256=hashlib.sha256(ast.unparse(module).encode()).hexdigest(),
        jobs_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), rule=COSINE_RULE)


def cosine_worker(plan, batch, entry):
    from run_review2_batch import complete
    output = batch/entry['id']
    output.mkdir(parents=True, exist_ok=True)
    cfg = _config(plan, batch, entry)
    if cfg.num_rounds < COSINE_RULE['round']:
        raise ValueError('Cosine runs must reach the declared round')
    if complete(output, cfg.num_rounds):
        if not (output/'cosine_threshold.json').is_file():
            raise RuntimeError('Run complete without cosine record; refusing to recompute from a different trajectory')
        return
    checkpoint = output/'latest_checkpoint.pt'
    if checkpoint.exists():  # same resume rule as the frozen review2 worker
        cfg.resume_checkpoint = str(checkpoint)
    engine, provenance = _cosine_engine(_Capture(COSINE_RULE['round'], output))
    path = output/'cosine_protocol.json'
    provenance['settings'] = {k: v for k, v in cfg.to_dict().items() if k != 'resume_checkpoint'}
    if path.is_file() and json.loads(path.read_text()) != provenance:
        raise RuntimeError('Cosine instrumentation or settings changed; use a new output')
    atomic_write_json(path, provenance)
    engine(cfg, variant=entry['variant'])
    if not (output/'cosine_threshold.json').is_file():
        raise RuntimeError('Declared round reached without a cosine record')
