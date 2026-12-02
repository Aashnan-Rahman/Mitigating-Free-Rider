"""Opt-in wall-clock instrumentation of the unchanged review2 engine (SPARC-FL, ordinary rounds).

Same method as segment_timing.py, which instruments train_v15_4 (the trap version):
an AST transform adds timing context managers only. No detector, training or RNG
expression is replaced, and every canonical source file stays byte-for-byte intact.
The stage mapping is the same, adapted to the review2 loop, whose scheduling block
starts with the variant test.
"""
from __future__ import annotations

import ast
import hashlib
from pathlib import Path

from segment_timing import COMPUTE, SEGMENTS, RoundTimer, _client_loop, _target, _with  # noqa: F401

SCHEDULING_TARGETS = {'active_start', 'monitored_start', 'quarantined_start', 'mode', 'trapped', 'trap', 'group_lookup'}


def _category(node):
    target, text = _target(node), ast.unparse(node)
    if target in SCHEDULING_TARGETS or (isinstance(node, ast.If) and (
            text.startswith("if variant != 'oracle' and round_index > config.warmup_rounds")
            or text.startswith("if variant == 'oracle':"))):
        return 'scheduling_seconds'
    if target in {'base_state', 'returned_for_aggregation', 'aggregated', 'fingerprints'}:
        return 'model_preparation_seconds'
    if target in {'new_removals', 'cycle_completed'} or (isinstance(node, ast.If) and text.startswith('if cycle_completed:')):
        return 'decision_seconds'
    if target == 'global_state' or text.startswith('model.load_state_dict('):
        return 'aggregation_seconds'
    if target == 'metrics':
        return 'evaluation_seconds'
    if isinstance(node, ast.For):
        return 'response_bookkeeping_seconds'
    return 'reporting_seconds'


def instrumented_engine(timer):
    """Instrumented train_review2.run_experiment plus reproducible transform provenance."""
    import train_review2 as engine
    path = Path(engine.__file__)
    source = path.read_text(encoding='utf-8')
    tree = ast.parse(source)
    function = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'run_experiment')
    loop = next(n for n in function.body if isinstance(n, ast.For)
                and isinstance(n.target, ast.Name) and n.target.id == 'round_index')
    if sum(isinstance(n, ast.For) and ast.unparse(n.target) == 'c' for n in loop.body) != 1:
        raise RuntimeError('Unexpected review2 client loop')
    scheduling_blocks = 0
    body = []
    for node in list(loop.body):
        target = _target(node)
        if target == 'round_start':
            body.extend([node, ast.parse('_segment_timer.begin(round_index)').body[0]])
            continue
        if isinstance(node, ast.For) and ast.unparse(node.target) == 'c':
            body.append(_client_loop(node))
            continue
        if isinstance(node, ast.If) and ast.unparse(node.test) == 'config.save_checkpoints':
            node.body = [_with('checkpoint_seconds', node.body)]
            body.append(node)
            continue
        category = _category(node)
        scheduling_blocks += category == 'scheduling_seconds' and isinstance(node, ast.If)
        body.append(_with(category, [node]))
    if scheduling_blocks != 2:
        raise RuntimeError('Scheduling blocks not identified; refusing an unverified stage mapping')
    body.extend(ast.parse('_segment_timer.finish(locals())').body)
    loop.body = body
    module = ast.Module(body=[function], type_ignores=[])
    ast.fix_missing_locations(module)
    transformed = ast.unparse(module)
    namespace = dict(engine.__dict__)
    namespace['_segment_timer'] = timer
    original_trap = engine.make_trap_state

    def timed_trap(*args, **kwargs):  # never called for SPARC-FL; kept for parity
        with timer.segment('trap_generation_seconds'):
            return original_trap(*args, **kwargs)

    namespace['make_trap_state'] = timed_trap
    exec(compile(module, str(path), 'exec'), namespace)
    provenance = dict(engine_source_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        transformed_function_sha256=hashlib.sha256(transformed.encode()).hexdigest(),
        instrumentation_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        base_instrumentation_sha256=hashlib.sha256((Path(__file__).parent/'segment_timing.py').read_bytes()).hexdigest(),
        description='AST context managers only on train_review2 (variant passive); canonical sources untouched; exclusive nested wall timers',
        segments=list(SEGMENTS), compute_segments=list(COMPUTE),
        communication='Not measured: local simulation, no network transport',
        publication='Instrumentation CSV writes excluded from round timers and separately accumulated')
    return namespace['run_experiment'], provenance
