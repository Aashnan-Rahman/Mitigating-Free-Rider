"""Build the v7.6 evidence tables and figures from completed runs only.

Same evidence rules as refresh_v75_evidence.py, with two changes for v7.6:
captions describe runs by repetition instead of by seed value, and an accuracy
table compares SPARC-FL (ordinary dispatch) with no-defense FedAvg and with an
oracle that excludes every free rider before training.

Reads the experiment checkout (SPARC_EXPERIMENT_ROOT, or the sibling
"Mitigating-Free-Rider" folder) without writing to it. A run is used only when
it records its full horizon. Every input file is listed with its SHA-256 in
generated/v76/provenance.json. Detector settings, plans and queues are untouched.
Main-study (96-run) evidence is reused unchanged from generated/multiseed.
"""
from pathlib import Path
import csv, hashlib, json, os, statistics
from datetime import datetime, timezone

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
_env = os.environ.get('SPARC_EXPERIMENT_ROOT')
EXP = Path(_env) if _env else (REPO.parent / 'Mitigating-Free-Rider')
RES = EXP / 'results'
OUT = HERE / 'generated/v76'
OUT.mkdir(parents=True, exist_ok=True)
provenance = []
# Evidence cutoff of this version. Runs that finished later are excluded so that a
# rebuild reproduces the same evidence; set SPARC_EVIDENCE_CUTOFF to move it.
CUTOFF = datetime.fromisoformat(os.environ.get('SPARC_EVIDENCE_CUTOFF', '2026-11-28T18:00:00+00:00'))
DS = {'mnist': 'MNIST', 'cifar10': 'CIFAR-10'}
SP = {'iid': 'IID', 'noniid': 'non-IID'}
ATT = ['FR1', 'FR2', 'FR3', 'FR4']
SETTINGS = [(d, s) for d in ['mnist', 'cifar10'] for s in ['iid', 'noniid']]


def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def read_json(p):
    provenance.append(dict(path=str(p.relative_to(EXP) if str(p).startswith(str(EXP)) else p), sha256=sha(p)))
    return json.loads(p.read_text(encoding='utf-8-sig'))
def read_rows(p):
    provenance.append(dict(path=str(p.relative_to(EXP) if str(p).startswith(str(EXP)) else p), sha256=sha(p)))
    with p.open(encoding='utf-8-sig', newline='') as h: return list(csv.DictReader(h))
def write(name, lines):
    (OUT / name).write_text('\n'.join(lines) + '\n', encoding='utf-8')


def run(batch, rid):
    """Outcome of one completed run, or None if it did not complete its horizon."""
    d = RES / batch / rid
    if not (d / 'run_config.json').exists(): return None
    r = json.loads((d / 'run_config.json').read_text(encoding='utf-8-sig'))
    if r.get('completed_rounds') != r.get('num_rounds'): return None  # incomplete runs are neither used nor hashed
    if datetime.fromtimestamp((d / 'run_config.json').stat().st_mtime, timezone.utc) > CUTOFF: return None  # finished after the cutoff
    r = read_json(d / 'run_config.json')
    g = read_rows(d / 'global_metrics.csv')
    assert [int(x['round']) for x in g] == list(range(1, r['num_rounds'] + 1)), rid
    cm = read_rows(d / 'client_metrics.csv'); rem = read_rows(d / 'removals.csv')
    fr = sorted({int(x['client_id']) for x in cm if x['is_free_rider'] == '1'})
    hon = [x for x in cm if x['is_free_rider'] == '0' and x.get('was_active', '1') == '1']
    withheld = 100 * sum(x['was_aggregated'] == '0' for x in hon) / len(hon) if hon else 0.0
    removed_fr = [x for x in rem if x['is_free_rider'] == '1']
    out = dict(batch=batch, id=rid, dataset=r['dataset'], split=r['distribution'], attack=r['attack_type'],
               share=int(round(100 * r['free_rider_pct'])), arm=r.get('detector_arm', 'combined'),
               alpha=r.get('dirichlet_alpha'), n_fr=len(fr), removed=r['removed_free_riders'],
               honest_removed=r['removed_honest_clients'], missed=r['missed_free_riders'],
               completion=(max(int(x['round']) for x in removed_fr) if r['missed_free_riders'] == 0 and removed_fr else None),
               accuracy=100 * r['final_global_accuracy'], withheld=withheld,
               honest_quarantined=r.get('honest_clients_ever_quarantined'),
               removal_rounds=sorted(int(x['round']) for x in removed_fr))
    if r['attack_type'] == 'MixedFR':  # fixed balanced assignment over sorted attacker IDs (clients/review3_attacks.py)
        kind = {c: ATT[i % 4] for i, c in enumerate(fr)}
        ids = {int(x['client_id']) for x in removed_fr}
        out['by_type'] = {a: sum(1 for c in fr if kind[c] == a and c in ids) for a in ATT}
        out['by_type_round'] = {a: max([int(x['round']) for x in removed_fr if kind[int(x['client_id'])] == a], default=None) for a in ATT}
    return out


def terminated(batch, rid):
    """Outcome of a run that stopped before its horizon and will not be resumed in this version."""
    d = RES / batch / rid
    r = read_json(d / 'run_config.json')
    assert r['completed_rounds'] < r['num_rounds'], rid
    g = read_rows(d / 'global_metrics.csv'); cm = read_rows(d / 'client_metrics.csv'); rem = read_rows(d / 'removals.csv')
    assert [int(x['round']) for x in g] == list(range(1, r['completed_rounds'] + 1)), rid
    fr = {int(x['client_id']) for x in cm if x['is_free_rider'] == '1'}
    acc = [100 * float(x['global_accuracy']) for x in g]
    return dict(id=rid, n_fr=len(fr), removed=sum(x['is_free_rider'] == '1' for x in rem),
                honest_removed=sum(x['is_free_rider'] == '0' for x in rem), last_round=r['completed_rounds'],
                stop_round=r['completed_rounds'] + 1, last_accuracy=acc[-1], peak_accuracy=max(acc),
                peak_round=1 + acc.index(max(acc)))


def status(batch):
    """Queue status, recorded for information only (it changes while a batch runs, so it is not hashed)."""
    p = RES / batch / 'experiment_status.json'
    return json.loads(p.read_text(encoding='utf-8-sig')) if p.exists() else {}


# ---------------------------------------------------------------- collect runs
main = {}
for x in read_rows(HERE / 'generated/multiseed/per_run.csv'):
    if x['seed'] == '42':
        main[(x['dataset'], x['split'], int(x['share']), x['attack'])] = dict(
            removed=int(x['tp']), honest_removed=int(x['fp']), completion=int(x['completion_round']) if x['completion_round'] else None,
            withheld=float(x['honest_excluded_pct']), accuracy=100 * float(x['final_accuracy']))

ordinary = {}
for share, batch in [(40, 'review2_03_passive_seed42'), (30, 'review2_07_passive_fr30_seed42')]:
    for d, s in SETTINGS:
        for a in ATT:
            o = run(batch, f'passive_{d}_{s}_{a}_fr{share}_seed42')
            if o: ordinary[(d, s, share, a)] = o

frozen, arms = {}, {}
for d, s in SETTINGS:
    for a in ATT:
        o = run('review3_01_perturbation_control_seed42', f'{d}_{s}_{a}_combined_fr40_trap_noise_scale0p0_unperturbed_challengesTrue')
        if o: frozen[(d, s, a)] = o
        for arm in ['norm_only', 'profile_only', 'sendback_only', 'no_memory']:
            o = run('review3_02_components_seed42', f'{d}_{s}_{a}_{arm}_fr40')
            if o: arms[(arm, d, s, a)] = o

attacks = {}
for d, s in SETTINGS:
    for a in ['OracleNormMatchedFR4', 'MixedFR']:
        o = run('review3_03_attacks_seed42', f'{d}_{s}_{a}_combined_fr40')
        if o: attacks[(a, d, s, 40)] = o
published = {}
for e in json.loads((EXP / 'configs/review2_05_published_attacks_seed42.json').read_text(encoding='utf-8-sig'))['experiments']:
    o = run('review2_05_published_attacks_seed42', e['id'])
    c = e['config']
    key = (c['attack_type'], c['dataset'], c['distribution'], int(round(100 * c['free_rider_pct'])))
    published[key] = o  # None marks a run that did not complete
# The Zhu 40% run stopped on a non-finite response and its batch is deferred: report it as terminated.
zhu40 = terminated('review2_05_published_attacks_seed42', 'paired_mnist_noniid_ZhuScaledDelta_fr40_seed42')
hetero = []
for e in json.loads((EXP / 'configs/review3_04_heterogeneity_seed42.json').read_text(encoding='utf-8-sig'))['experiments']:
    o = run('review3_04_heterogeneity_seed42', e['id'])
    if o: hetero.append(o)
honest_only = {}
for d, s in SETTINGS:
    o = run('review2_01_honest_seed42', f'paired_{d}_{s}_FR3_fr0_seed42')
    if o: honest_only[(d, s)] = o


def finished_before_cutoff(p):
    return datetime.fromtimestamp(p.stat().st_mtime, timezone.utc) <= CUTOFF


def oracle_accuracy(d, s, share):
    """Final accuracy when every free rider is excluded before training (no detector).

    The oracle never aggregates a free rider, so its accuracy does not depend on the
    attack strategy; one run per dataset, partition and prevalence covers FR1--FR4.
    """
    p = RES / 'review2_04_oracle_seed42' / f'oracle_{d}_{s}_FR3_fr{share}_seed42'
    rc = p / 'run_config.json'
    if not rc.exists(): return None
    r = json.loads(rc.read_text(encoding='utf-8-sig'))
    if r.get('completed_rounds') != r.get('num_rounds') or not finished_before_cutoff(rc): return None
    r = read_json(rc)
    g = read_rows(p / 'global_metrics.csv')
    assert [int(x['round']) for x in g] == list(range(1, r['num_rounds'] + 1)), p.name
    return 100 * r['final_global_accuracy']


def no_defense_accuracy(d, s, share, a):
    """Final accuracy of ordinary FedAvg that aggregates every response, free riders included."""
    p = RES / f'fedavg_{d}_baseline_seed42_fr30_fr40' / f'fedavg_{d}_{s}_{a}_fr{share}_seed42' / 'summary.json'
    if not p.exists(): return None
    r = json.loads(p.read_text(encoding='utf-8-sig'))
    if r.get('completed_rounds') != 100 or not finished_before_cutoff(p): return None
    return 100 * read_json(p)['final_accuracy']


oracle = {(d, s, share): oracle_accuracy(d, s, share) for d, s in SETTINGS for share in (30, 40)}
nodef = {(d, s, share, a): no_defense_accuracy(d, s, share, a) for d, s in SETTINGS for share in (30, 40) for a in ATT}

# ---------------------------------------------------------------- numbers for the text
def pct(v): return f'{v:.1f}'
N = {}
ordinary_complete = all(o['removed'] == o['n_fr'] and o['honest_removed'] == 0 for o in ordinary.values())
N['ordinary_runs'] = len(ordinary)
N['ordinary_fr_removed'] = sum(o['removed'] for o in ordinary.values())
N['ordinary_fr_total'] = sum(o['n_fr'] for o in ordinary.values())
N['ordinary_honest_removed'] = sum(o['honest_removed'] for o in ordinary.values())
for share in (30, 40):
    ow = [o['withheld'] for k, o in ordinary.items() if k[2] == share]
    cw = [main[(k[0], k[1], share, k[3])]['withheld'] for k in ordinary if k[2] == share]
    N[f'ord_wh_max_{share}'] = max(ow); N[f'chal_wh_min_{share}'] = min(cw); N[f'chal_wh_max_{share}'] = max(cw)
    same = [k for k in ordinary if k[2] == share and ordinary[k]['completion'] == main[(k[0], k[1], share, k[3])]['completion']]
    N[f'same_round_{share}'] = len(same)
    N[f'acc_diff_max_{share}'] = max(abs(ordinary[k]['accuracy'] - main[(k[0], k[1], share, k[3])]['accuracy']) for k in ordinary if k[2] == share)
N['frozen_runs'] = len(frozen)
N['frozen_removed'] = sum(o['removed'] for o in frozen.values())
N['frozen_complete'] = sum(o['missed'] == 0 for o in frozen.values())
for arm in ['norm_only', 'profile_only', 'sendback_only', 'no_memory']:
    rs = [o for k, o in arms.items() if k[0] == arm]
    N[f'{arm}_runs'] = len(rs); N[f'{arm}_removed'] = sum(o['removed'] for o in rs)
    N[f'{arm}_complete'] = sum(o['missed'] == 0 for o in rs); N[f'{arm}_honest'] = sum(o['honest_removed'] for o in rs)
    N[f'{arm}_honest_runs'] = sum(o['honest_removed'] > 0 for o in rs)
N['arm_runs_total'] = len(arms)
N['attack_runs'] = len(attacks)
N['published_completed'] = sum(o is not None for o in published.values())
N['published_total'] = len(published)
N['hetero_completed'] = len(hetero)

# ---------------------------------------------------------------- Table: accuracy against no defense and the oracle
WORDS = {0: 'no', 1: 'one', 2: 'two', 3: 'three', 4: 'all four'}
def f2(v): return '--' if v is None else f'{v:.2f}'
Acc = [r'\begin{table}[!t]\centering\footnotesize\setlength{\tabcolsep}{2.4pt}',
       r'\caption{Final test accuracy (\%) with free riders present. SPARC-FL uses ordinary dispatch. The oracle excludes every free rider '
       r'before training and serves as an honest-only reference.}\label{tab:accuracy}',
       r'\begin{tabular}{llc cc cc c}\toprule',
       r'& & & \multicolumn{2}{c}{No defense} & \multicolumn{2}{c}{SPARC-FL} & \\ \cmidrule(lr){4-5}\cmidrule(lr){6-7}',
       r'Dataset & Partition & FR (\%) & Mean & Worst & Mean & Worst & Oracle \\ \midrule']
short_sparc, short_nodef, oracle_pairs = [], [], set()
for d, s in SETTINGS:
    for share in (30, 40):
        sp = [ordinary[(d, s, share, a)]['accuracy'] for a in ATT]
        nd = [nodef[(d, s, share, a)] for a in ATT]
        orc = oracle[(d, s, share)]
        assert all(v is not None for v in nd), (d, s, share)
        if orc is not None:
            oracle_pairs.add((d, s))
            short_sparc += [orc - v for v in sp]; short_nodef += [orc - v for v in nd]
        label = (DS[d], SP[s]) if share == 30 else ('', '')
        Acc.append(f'{label[0]} & {label[1]} & {share} & {statistics.mean(nd):.2f} & {min(nd):.2f} & '
                   f'{statistics.mean(sp):.2f} & {min(sp):.2f} & {f2(orc)}' + r' \\')
    if (d, s) != SETTINGS[-1]: Acc.append(r'\midrule' if s == 'noniid' else r'\cmidrule(lr){2-8}')
Acc += [r'\bottomrule\end{tabular}',
        r'\par\smallskip\parbox{\columnwidth}{\scriptsize Mean and worst over FR1--FR4; matched runs share the data partition, '
        r'free-rider identities and initialization. No defense: FedAvg aggregating every response. Oracle: one run per row, '
        r'valid for all four strategies because no free-rider response is ever aggregated'
        + ('' if len(oracle_pairs) == 4 else r'; --: not available') + r'.}', r'\end{table}']
write('accuracy_table.tex', Acc)
N['oracle_settings'] = len(oracle_pairs)
N['acc_max_shortfall'] = max(short_sparc); N['acc_mean_shortfall'] = statistics.mean(short_sparc)
N['nodef_max_shortfall'] = max(short_nodef)

macros = {
    'OrdRuns': str(N['ordinary_runs']), 'OrdRemoved': f"{N['ordinary_fr_removed']:,}", 'OrdHonestRemoved': str(N['ordinary_honest_removed']),
    'OrdWithheldMax': pct(max(N['ord_wh_max_30'], N['ord_wh_max_40'])),
    'ChalWithheldMin': pct(min(N['chal_wh_min_30'], N['chal_wh_min_40'])), 'ChalWithheldMax': pct(max(N['chal_wh_max_30'], N['chal_wh_max_40'])),
    'OrdSameRound': str(N['same_round_30'] + N['same_round_40']),
    'OrdAccDiffMax': f"{max(N['acc_diff_max_30'], N['acc_diff_max_40']):.2f}",
    'OracleSettings': WORDS[len(oracle_pairs)],
    'AccMaxShortfall': f"{N['acc_max_shortfall']:.2f}", 'AccMeanShortfall': f"{N['acc_mean_shortfall']:.2f}",
    'NoDefMaxShortfall': f"{N['nodef_max_shortfall']:.2f}",
}
write('numbers.tex', [r'\newcommand{\%s}{%s}' % (k, v) for k, v in macros.items()])

# ---------------------------------------------------------------- Table: dispatch at both prevalences
def rnd(v): return '--' if v is None else str(v)
T = [r'\begin{table*}[!t]\centering\footnotesize\setlength{\tabcolsep}{4pt}',
     r'\caption{Ordinary versus challenge dispatch at both prevalences. Every run removes all free riders and no honest client.}\label{tab:passive}',
     r'\begin{tabular}{ll cccc @{\hspace{14pt}} cccc}\toprule',
     r'& & \multicolumn{4}{c}{30\% free riders} & \multicolumn{4}{c}{40\% free riders} \\',
     r'\cmidrule(lr){3-6}\cmidrule(lr){7-10}',
     r'& & \multicolumn{2}{c}{Completion round} & \multicolumn{2}{c}{Honest withheld (\%)} & \multicolumn{2}{c}{Completion round} & \multicolumn{2}{c}{Honest withheld (\%)} \\',
     r'\cmidrule(lr){3-4}\cmidrule(lr){5-6}\cmidrule(lr){7-8}\cmidrule(lr){9-10}',
     r'Setting & Attack & Ord. & Chal. & Ord. & Chal. & Ord. & Chal. & Ord. & Chal. \\ \midrule']
for d, s in SETTINGS:
    for i, a in enumerate(ATT):
        cells = []
        for share in (30, 40):
            o = ordinary[(d, s, share, a)]; m = main[(d, s, share, a)]
            assert o['removed'] == o['n_fr'] == m['removed'] and o['honest_removed'] == m['honest_removed'] == 0
            cells += [rnd(o['completion']), rnd(m['completion']), pct(o['withheld']), pct(m['withheld'])]
        label = f'{DS[d]} {SP[s]}' if i == 0 else ''
        T.append(f'{label} & {a} & ' + ' & '.join(cells) + r' \\')
    T.append(r'\midrule' if (d, s) != ('cifar10', 'noniid') else r'\bottomrule')
T += [r'\end{tabular}',
      r'\par\smallskip\parbox{.97\textwidth}{\scriptsize Ord.: ordinary dispatch (global model in every audit slot; non-quarantined responses aggregated). '
      r'Chal.: challenge dispatch, the matched run of the main grid. Both use the same slots, statistics and confirmation rule. '
      r'Withheld: active honest client-rounds not aggregated. Final accuracy differs between modes by at most '
      + f"{max(N['acc_diff_max_30'], N['acc_diff_max_40']):.2f}" + r' percentage points.}', r'\end{table*}']
write('dispatch_table.tex', T)

# ---------------------------------------------------------------- Figure: honest withholding by mode and prevalence
F = [r'\begin{figure}[!t]\centering\begin{tikzpicture}',
     r'\begin{axis}[ybar,width=\columnwidth,height=4.6cm,bar width=6.2pt,enlarge x limits=0.15,ymin=0,ymax=19,',
     r' ylabel={Honest client-rounds withheld (\%)},ylabel style={font=\footnotesize},',
     r' symbolic x coords={MI,MN,CI,CN},xtick=data,',
     r' xticklabels={{MNIST\\IID},{MNIST\\non-IID},{CIFAR-10\\IID},{CIFAR-10\\non-IID}},',
     r' xticklabel style={align=center,font=\footnotesize},yticklabel style={font=\footnotesize},',
     r' ymajorgrids,grid style={black!8},axis line style={black!40},tick style={black!40},',
     r' nodes near coords,every node near coord/.append style={font=\tiny,rotate=90,anchor=west,text=black!75,',
     r'  /pgf/number format/.cd,fixed,precision=1,zerofill},',
     r' legend style={at={(0.5,1.02)},anchor=south,font=\scriptsize,draw=none,/tikz/every even column/.append style={column sep=6pt}},',
     r' legend columns=2,legend cell align=left]']
keymap = {('mnist', 'iid'): 'MI', ('mnist', 'noniid'): 'MN', ('cifar10', 'iid'): 'CI', ('cifar10', 'noniid'): 'CN'}
series = [('Ordinary, 30\\%', 'ordinaryblue!45', 30, 'o'), ('Ordinary, 40\\%', 'ordinaryblue', 40, 'o'),
          ('Challenge, 30\\%', 'challengeaqua!45', 30, 'c'), ('Challenge, 40\\%', 'challengeaqua', 40, 'c')]
for name, colour, share, mode in series:
    pts = []
    for (d, s), key in keymap.items():
        v = [(ordinary[(d, s, share, a)]['withheld'] if mode == 'o' else main[(d, s, share, a)]['withheld']) for a in ATT]
        pts.append(f'({key},{statistics.mean(v):.3f})')
    F.append(r'\addplot[draw=' + colour + ',fill=' + colour + r',line width=0pt] coordinates {' + ' '.join(pts) + '};')
    F.append(r'\addlegendentry{' + name + '}')
F += [r'\end{axis}\end{tikzpicture}',
      r'\caption{Honest responses withheld from aggregation under each dispatch mode (mean over FR1--FR4). '
      r'Table~\ref{tab:passive} gives each attack. Both modes remove all ' + str(N['ordinary_fr_total']) + r' free riders in these settings and no honest client.}',
      r'\label{fig:dispatch-withheld}', r'\end{figure}']
write('dispatch_withheld_figure.tex', F)

# ---------------------------------------------------------------- Table: component and perturbation ablations
ARM_COLS = [('full', 'Full'), ('ordinary', 'Ordinary'), ('frozen', 'Frozen'), ('no_memory', 'Adjacent'),
            ('norm_only', 'Norm only'), ('profile_only', 'Profile only'), ('sendback_only', 'Sendback only')]
def cell_of(arm, d, s, a):
    if arm == 'full':
        m = main[(d, s, 40, a)]; return m['removed'], m['completion'], m['honest_removed']
    o = ordinary[(d, s, 40, a)] if arm == 'ordinary' else frozen[(d, s, a)] if arm == 'frozen' else arms[(arm, d, s, a)]
    return o['removed'], o['completion'], o['honest_removed']
def fmt(removed, completion, honest):
    core = (r'\textbf{' + str(removed) + '}' if removed < 40 else str(removed))
    core += (r'\,\textsubscript{' + str(completion) + '}' if completion else '')
    return core + (r'\,$^{\dagger' + str(honest) + '}$' if honest else '')
A = [r'\begin{table*}[!t]\centering\footnotesize\setlength{\tabcolsep}{5pt}',
     r'\caption{Ablation of dispatch, perturbation and detector components in every setting (40\% free riders, 40 per run). '
     r'Cells give free riders removed, with the completion round as a subscript when all 40 are removed.}\label{tab:ablation-matrix}',
     r'\begin{tabular}{ll ccc c ccc}\toprule',
     r'& & \multicolumn{3}{c}{Dispatch (both statistics, retained evidence)} & \multicolumn{1}{c}{Evidence} & \multicolumn{3}{c}{Single evidence channel} \\',
     r'\cmidrule(lr){3-5}\cmidrule(lr){6-6}\cmidrule(lr){7-9}',
     r'Setting & Attack & ' + ' & '.join(n for _, n in ARM_COLS) + r' \\ \midrule']
totals = {k: [0, 0, 0] for k, _ in ARM_COLS}
missed_by_attack = {k: {} for k, _ in ARM_COLS}
honest_runs = {k: 0 for k, _ in ARM_COLS}
for d, s in SETTINGS:
    for i, a in enumerate(ATT):
        cells = []
        for arm, _ in ARM_COLS:
            r_, c_, h_ = cell_of(arm, d, s, a); cells.append(fmt(r_, c_, h_))
            totals[arm][0] += r_; totals[arm][1] += (r_ == 40); totals[arm][2] += h_
            if r_ < 40: missed_by_attack[arm][a] = missed_by_attack[arm].get(a, 0) + 1
            if h_: honest_runs[arm] += 1
        label = f'{DS[d]} {SP[s]}' if i == 0 else ''
        A.append(f'{label} & {a} & ' + ' & '.join(cells) + r' \\')
    A.append(r'\midrule')
A.append(r'\multicolumn{2}{l}{Free riders removed (of 640)} & ' + ' & '.join(str(totals[k][0]) for k, _ in ARM_COLS) + r' \\')
A.append(r'\multicolumn{2}{l}{Settings with full removal (of 16)} & ' + ' & '.join(str(totals[k][1]) for k, _ in ARM_COLS) + r' \\')
A.append(r'\multicolumn{2}{l}{Honest clients removed} & ' + ' & '.join(str(totals[k][2]) for k, _ in ARM_COLS) + r' \\ \bottomrule')
A += [r'\end{tabular}',
      r'\par\smallskip\parbox{.97\textwidth}{\scriptsize Full: the matched run of the main grid (challenge dispatch, $\gamma=0.01$, norm, profile and sendback evidence, '
      r'evidence retained across ambiguous cycles). Ordinary: global model in the audit slots. Frozen: challenge slots carry an unperturbed frozen copy '
      r'($\gamma=0$) and responses are still withheld. Adjacent: adjacent cycles only, so removal still needs two same-component certificates but they must come from adjacent cycles. '
      r'Single-channel arms keep challenge dispatch; the norm and profile arms nominate on one statistic and disable exact sendback. Bold: incomplete removal. '
      r'$\dagger n$: $n$ honest clients removed.}', r'\end{table*}']
write('ablation_matrix_table.tex', A)
N.update({f'tot_{k}': v for k, v in totals.items()})

ARM_ROWS = [('full', 'Full detector'), ('ordinary', 'Ordinary dispatch'), ('frozen', r'Frozen copy ($\gamma{=}0$)'),
            ('no_memory', 'Adjacent cycles only'), ('norm_only', 'Norm only'), ('profile_only', 'Profile only'),
            ('sendback_only', 'Sendback only')]
def incomplete(arm):
    m = missed_by_attack[arm]
    return ', '.join(f'{a} ({m[a]})' for a in ATT if a in m) or '--'
B = [r'\begin{table}[!t]\centering\footnotesize\setlength{\tabcolsep}{3pt}',
     r'\caption{Ablation summary (40\% free riders, 16 settings and 640 free riders per arm).}\label{tab:ablation}',
     r'\begin{tabular}{lccc>{\raggedright\arraybackslash}p{1.95cm}}\toprule',
     r'& Removed & Full & Honest & Incomplete \\',
     r'Arm & (of 640) & (of 16) & removed & by attack \\ \midrule']
for arm, name in ARM_ROWS:
    h = totals[arm][2]
    hon = f'{h} ({honest_runs[arm]} runs)' if h else '0'
    B.append(f'{name} & {totals[arm][0]} & {totals[arm][1]} & {hon} & {incomplete(arm)}' + r' \\')
    if arm == 'full': B.append(r'\midrule')
B += [r'\bottomrule\end{tabular}',
      r'\par\smallskip\parbox{\columnwidth}{\scriptsize Arms are defined in Sections~\ref{sec:dispatch} and~\ref{sec:ablation}. '
      r'Incomplete: settings without full removal, by attack. Supplementary Table~S7 gives every setting.}', r'\end{table}']
write('ablation_table.tex', B)
N['ablation_missed_by_attack'] = missed_by_attack
N['ablation_honest_runs'] = honest_runs

# ---------------------------------------------------------------- Figure: removals by arm, stacked by attack
arm_fig = [('full', 'Full'), ('ordinary', 'Ordinary'), ('frozen', 'Frozen'), ('no_memory', 'Adjacent\\\\cycles'),
           ('norm_only', 'Norm\\\\only'), ('profile_only', 'Profile\\\\only'), ('sendback_only', 'Send-\\\\back')]
colours = {'FR1': 'fr1col', 'FR2': 'fr2col', 'FR3': 'fr3col', 'FR4': 'fr4col'}
G = [r'\begin{figure}[!t]\centering\begin{tikzpicture}',
     r'\begin{axis}[ybar stacked,width=\columnwidth,height=4.5cm,bar width=13pt,ymin=0,ymax=720,enlarge x limits=0.08,',
     r' ylabel={Free riders removed (of 640)},ylabel style={font=\footnotesize},ytick={0,160,320,480,640},',
     r' symbolic x coords={' + ','.join(k for k, _ in arm_fig) + r'},xtick=data,',
     r' xticklabels={' + ','.join('{' + n + '}' for _, n in arm_fig) + r'},',
     r' xticklabel style={align=center,font=\scriptsize},yticklabel style={font=\footnotesize},',
     r' ymajorgrids,grid style={black!8},axis line style={black!40},tick style={black!40},',
     r' legend style={at={(0.5,1.02)},anchor=south,font=\scriptsize,draw=none,/tikz/every even column/.append style={column sep=6pt}},',
     r' legend columns=4,legend cell align=left,clip=false]']
for a in ATT:
    pts = []
    for arm, _ in arm_fig:
        pts.append(f'({arm},{sum(cell_of(arm, d, s, a)[0] for d, s in SETTINGS)})')
    G.append(r'\addplot[draw=white,line width=.3pt,fill=' + colours[a] + r'] coordinates {' + ' '.join(pts) + '};')
    G.append(r'\addlegendentry{' + a + '}')
for arm, _ in arm_fig:
    h = totals[arm][2]
    G.append(r'\node[font=\scriptsize,anchor=south,text=' + ('removal' if h else 'black!60') + r'] at (axis cs:' + arm + f',{totals[arm][0]})' + '{' + (f'{h} hon.' if h else '0 hon.') + '};')
G += [r'\end{axis}\end{tikzpicture}',
      r'\caption{Where each ablation loses detection (40\% free riders, four dataset--partition settings per attack, 160 free riders per attack). '
      r'Labels above the bars give honest clients removed. Arms are defined in Table~\ref{tab:ablation}.}',
      r'\label{fig:ablation}', r'\end{figure}']
write('ablation_figure.tex', G)

# ---------------------------------------------------------------- Table: adaptive, mixed and published attacks
R = [r'\begin{table}[!t]\centering\footnotesize\setlength{\tabcolsep}{3.2pt}',
     r'\caption{Adaptive, mixed and published attacks.}\label{tab:attacks}',
     r'\begin{tabular}{llcccc}\toprule',
     r'Attack & Setting & Removed & Hon. & Round & Acc. (\%) \\ \midrule']
def arow(name, o, setting):
    rem = (r'\textbf{' if o['missed'] else '') + f"{o['removed']}/{o['n_fr']}" + ('}' if o['missed'] else '')
    return f"{name} & {setting} & {rem} & {o['honest_removed']} & {rnd(o['completion'])} & {o['accuracy']:.2f}" + r' \\'
for a, label in [('OracleNormMatchedFR4', 'NM-FR4'), ('MixedFR', 'Mixed')]:
    for i, (d, s) in enumerate(SETTINGS):
        R.append(arow(label if i == 0 else '', attacks[(a, d, s, 40)], f'{DS[d]} {SP[s]}'))
    R.append(r'\midrule')
for (a, d, s, share), label in [(('FraboniDecay', 'mnist', 'noniid', 30), 'Fraboni'), (('FraboniDecay', 'mnist', 'noniid', 40), ''),
                                (('ZhuScaledDelta', 'mnist', 'noniid', 30), 'Zhu')]:
    o = published[(a, d, s, share)]
    assert o is not None
    R.append(arow(label, o, f'MNIST non-IID, {share}\\%'))
assert published[('ZhuScaledDelta', 'mnist', 'noniid', 40)] is None
R.append(f" & MNIST non-IID, 40\\% & \\textbf{{{zhu40['removed']}/{zhu40['n_fr']}}}$^{{\\ddagger}}$ & {zhu40['honest_removed']} & -- & --" + r' \\')
R += [r'\bottomrule\end{tabular}',
      r'\par\smallskip\parbox{\columnwidth}{\scriptsize 40\% free riders unless stated; 100 clients, 100 rounds. Removed: free riders removed / present (bold: incomplete). '
      r'Hon.: honest removals. Round: completion round. NM-FR4: FR4 rescaled to the previous round\textquotesingle s median honest norm (oracle information). '
      r'Mixed: 10 clients each of FR1--FR4. Matched standard FR4 runs of the main grid remove 40/40 in all four settings. '
      r'$\ddagger$ Terminated: the run stopped at round ' + str(zhu40['stop_round']) + r' on a non-finite response, with no removal before then; '
      r'accuracy was ' + f"{zhu40['last_accuracy']:.2f}" + r'\% at round ' + str(zhu40['last_round']) + r', its last completed round, so no round-100 accuracy exists.}', r'\end{table}']
N['zhu40'] = zhu40
write('attack_table.tex', R)
mix = {(d, s): attacks[('MixedFR', d, s, 40)]['by_type'] for d, s in SETTINGS}
mixr = {(d, s): attacks[('MixedFR', d, s, 40)]['by_type_round'] for d, s in SETTINGS}

# ---------------------------------------------------------------- Figure: removal timelines under the attack set
lines = []
def cum(o):
    rr = o['removal_rounds']; return [(t, 100 * sum(x <= t for x in rr) / o['n_fr']) for t in range(0, 101, 10)]
curves = [('NM-FR4, CIFAR-10 IID', attacks[('OracleNormMatchedFR4', 'cifar10', 'iid', 40)], 'fr4col', 'solid', 'square*'),
          ('NM-FR4, other three', attacks[('OracleNormMatchedFR4', 'mnist', 'iid', 40)], 'fr4col', 'dashed', 'square'),
          ('Mixed, CIFAR-10 IID', attacks[('MixedFR', 'cifar10', 'iid', 40)], 'fr2col', 'solid', '*'),
          ('Mixed, CIFAR-10 non-IID', attacks[('MixedFR', 'cifar10', 'noniid', 40)], 'fr2col', 'dashed', 'o'),
          ('Mixed, MNIST (both)', attacks[('MixedFR', 'mnist', 'iid', 40)], 'fr1col', 'solid', 'triangle*'),
          ('Zhu, MNIST non-IID 30\\%', published[('ZhuScaledDelta', 'mnist', 'noniid', 30)], 'fr3col', 'solid', 'diamond*')]
for k in [('OracleNormMatchedFR4', 'mnist', 'iid', 40), ('OracleNormMatchedFR4', 'mnist', 'noniid', 40),
          ('OracleNormMatchedFR4', 'cifar10', 'noniid', 40)]:
    assert attacks[k]['removal_rounds'] == []  # the "other three" curve stands for all three
assert attacks[('MixedFR', 'mnist', 'iid', 40)]['removal_rounds'] == attacks[('MixedFR', 'mnist', 'noniid', 40)]['removal_rounds']
H = [r'\begin{figure}[!t]\centering\begin{tikzpicture}',
     r'\begin{axis}[width=\columnwidth,height=4.5cm,xmin=0,xmax=100,ymin=-4,ymax=104,xtick={0,20,...,100},ytick={0,25,50,75,100},',
     r' xlabel={Round},ylabel={Free riders removed (\%)},label style={font=\footnotesize},tick label style={font=\footnotesize},',
     r' grid=major,grid style={black!8},axis line style={black!40},tick style={black!40},',
     r' legend style={at={(0.5,1.02)},anchor=south,font=\scriptsize,draw=none,/tikz/every even column/.append style={column sep=5pt}},',
     r' legend columns=2,legend cell align=left]']
for name, o, col, style, mark in curves:
    pts = ' '.join(f'({t},{v:.1f})' for t, v in cum(o))
    H.append(r'\addplot[const plot,' + style + ',line width=1.1pt,color=' + col + ',mark=' + mark + r',mark size=1.5pt,mark options={solid}] coordinates {' + pts + '};')
    H.append(r'\addlegendentry{' + name + '}')
H.append(r'\addplot[only marks,mark=x,mark size=3.2pt,line width=1.1pt,color=removal] coordinates {(' + str(zhu40['stop_round']) + f",{100 * zhu40['removed'] / zhu40['n_fr']:.1f})" + '};')
H.append(r'\addlegendentry{Zhu 40\%, terminated}')
H += [r'\end{axis}\end{tikzpicture}',
      r'\caption{Cumulative removal under the adaptive, mixed and published attacks. Each matched standard FR1--FR4 run reaches 100\% by round 30 '
      r'in the MNIST settings and by round 60 in CIFAR-10. Fraboni runs (not shown) reach 100\% at round 30. The cross marks the Zhu 40\% run, which removed '
      r'no free rider before it stopped at round ' + str(zhu40['stop_round']) + r' (Table~\ref{tab:attacks}).}',
      r'\label{fig:attack-timeline}', r'\end{figure}']
write('attack_timeline_figure.tex', H)

# ---------------------------------------------------------------- Table: leave-one-out scaling (synthetic)
analysis = read_json(RES / 'review3_00_analysis_seed42/metrics_scaling_and_std_checks/analysis.json')
sc = {}
for x in analysis['scaling']: sc.setdefault(x['clients'], []).append(x)
S = [r'\begin{table}[!t]\centering\footnotesize\setlength{\tabcolsep}{5pt}',
     r'\caption{Synthetic scaling of one audit cycle with the client count (8 tensors, one PyTorch thread, three repeats).}\label{tab:scaling}',
     r'\begin{tabular}{rcccc}\toprule',
     r'& \multicolumn{2}{c}{Leave-one-out features} & \multicolumn{2}{c}{Split and certificates} \\ \cmidrule(lr){2-3}\cmidrule(lr){4-5}',
     r'$N$ & Mean (s) & Ratio to $N{=}100$ & Mean (s) & Ratio to $N{=}100$ \\ \midrule']
base_f = statistics.mean(x['feature_seconds'] for x in sc[100]); base_d = statistics.mean(x['decision_seconds'] for x in sc[100])
for n in sorted(sc):
    f = statistics.mean(x['feature_seconds'] for x in sc[n]); dd = statistics.mean(x['decision_seconds'] for x in sc[n])
    S.append(f'{n:,} & {f:.2f} & {f/base_f:.1f} & {dd:.3f} & {dd/base_d:.1f}' + r' \\')
    N[f'scale_feat_{n}'] = f; N[f'scale_dec_{n}'] = dd
S += [r'\bottomrule\end{tabular}',
      r'\par\smallskip\parbox{\columnwidth}{\scriptsize Synthetic continuous profiles without full models; one paired decision per repeat. '
      r'Quadratic growth would give ratios of 25 and 100.}', r'\end{table}']
write('scaling_table.tex', S)
import math
N['scale_feat_exp'] = math.log(N['scale_feat_1000'] / N['scale_feat_100']) / math.log(10)
N['scale_dec_exp'] = math.log(N['scale_dec_1000'] / N['scale_dec_100']) / math.log(10)

# ---------------------------------------------------------------- Table: STD-DAGMM in an approximation of Lin et al.'s setting
Lrows = []
for rid, eta in [('lin_mnist_iid_dwa_eta0p3', 0.3), ('lin_mnist_iid_dwa_eta1p0', 1.0)]:
    d = RES / 'review3_00b_lin_validation_seed42' / rid
    g = read_rows(d / 'global_metrics.csv')
    Lrows.append(dict(eta=eta, rounds=len(g), auc=statistics.mean(float(x['energy_auc']) for x in g),
                      auc_min=min(float(x['energy_auc']) for x in g),
                      fr_flag=sum(int(x['flagged_free_riders']) > 0 for x in g),
                      hon_flag=statistics.mean(int(x['flagged_honest']) for x in g),
                      fit=statistics.mean(float(x['fit_seconds']) for x in g)))
Lt = [r'\begin{table}[!t]\centering\footnotesize\setlength{\tabcolsep}{4pt}',
      r'\caption{STD-DAGMM in an approximation of Lin \emph{et al.}\textquotesingle s MNIST setting (one free rider among 100 clients, 10 rounds).}\label{tab:lin}',
      r'\begin{tabular}{ccccc}\toprule',
      r'Global rate & Mean AUROC & Rounds free rider & Honest flags & Fitting \\',
      r'$\eta$ & (min) & flagged & per round & (s/round) \\ \midrule']
for x in Lrows:
    Lt.append(f"{x['eta']:.1f} & {x['auc']:.2f} ({x['auc_min']:.2f}) & {x['fr_flag']}/{x['rounds']} & {x['hon_flag']:.1f} & {x['fit']:.0f}" + r' \\')
Lt += [r'\bottomrule\end{tabular}',
       r'\par\smallskip\parbox{\columnwidth}{\scriptsize Two-layer fully connected model, one local epoch, delta-weight attack (DWA). Unstated details '
       r'(hidden width, optimizer, autoencoder epochs) were declared before the runs. Labels are used only after scoring.}', r'\end{table}']
write('lin_table.tex', Lt)
N['lin'] = Lrows

# ---------------------------------------------------------------- Table: heterogeneity (completed runs only)
ALPHAS = (0.1, 0.5, 1.0)
het = {(o['dataset'], o['attack'] if o['share'] else 'honest', o['alpha']): o for o in hetero}
def het_cell(d, pop, alpha):
    """(removed text, honest removed, accuracy) at one alpha; alpha 0.5 comes from the matched reference runs."""
    if alpha == 0.5:
        if pop == 'honest':
            o = honest_only.get((d, 'noniid')); return ('--', o['honest_removed'], o['accuracy']) if o else None
        m = main[(d, 'noniid', 40, pop)]; return (f"{m['removed']}/40", m['honest_removed'], m['accuracy'])
    o = het.get((d, pop, alpha))
    if not o: return None
    return ('--' if pop == 'honest' else f"{o['removed']}/{o['n_fr']}", o['honest_removed'], o['accuracy'])
def bold_if_missed(txt): return txt if txt in ('--', '40/40') else r'\textbf{' + txt + '}'
Ht = [r'\begin{table*}[!t]\centering\footnotesize\setlength{\tabcolsep}{5pt}',
      r'\caption{Heterogeneity: non-IID data with Dirichlet $\alpha=0.1$ (strong label skew), $0.5$ (main setting) and $1.0$, 40\% free riders, challenge dispatch.}\label{tab:hetero}',
      r'\begin{tabular}{ll ccc ccc ccc}\toprule',
      r'& & \multicolumn{3}{c}{Free riders removed} & \multicolumn{3}{c}{Honest clients removed} & \multicolumn{3}{c}{Final accuracy (\%)} \\',
      r'\cmidrule(lr){3-5}\cmidrule(lr){6-8}\cmidrule(lr){9-11}',
      r'Dataset & Population & ' + ' & '.join([f'$\\alpha{{=}}{a}$' for a in ALPHAS] * 3) + r' \\ \midrule']
pops = [('honest', 'Honest only'), ('FR3', 'FR3'), ('FR4', 'FR4')]
het_rows = []
for d in ['mnist', 'cifar10']:
    for i, (pop, name) in enumerate(pops):
        cells = [het_cell(d, pop, a) for a in ALPHAS]
        if any(c is None for c in cells): continue
        het_rows.append((d, pop, cells))
        Ht.append(f"{DS[d] if i == 0 else ''} & {name} & " + ' & '.join(bold_if_missed(c[0]) for c in cells) + ' & '
                  + ' & '.join(str(c[1]) for c in cells) + ' & ' + ' & '.join(f'{c[2]:.2f}' for c in cells) + r' \\')
    if d == 'mnist': Ht.append(r'\midrule')
Ht += [r'\bottomrule\end{tabular}',
       r'\par\smallskip\parbox{.97\textwidth}{\scriptsize The $\alpha=0.5$ columns are the matched honest-only and main-grid runs. '
       r'Bold: incomplete removal. Honest-only federations have 100 honest clients, so their accuracy is not directly comparable with the 60 honest clients of the 40\% runs.}',
       r'\end{table*}']
write('hetero_table.tex', Ht)
N['hetero_cells'] = {f'{d}_{p}': [list(c) for c in cells] for d, p, cells in het_rows}
N['hetero'] = [{k: o[k] for k in ['id', 'alpha', 'share', 'attack', 'removed', 'n_fr', 'honest_removed', 'honest_quarantined', 'withheld', 'accuracy']} for o in hetero]

# ---------------------------------------------------------------- Table: experiment inventory
low = status('review2_02_low_share_seed42'); hon = status('review2_01_honest_seed42')
n_nodef = sum(v is not None for v in nodef.values()); n_oracle = sum(v is not None for v in oracle.values())
inv = [('Main grid', '30, 40', '3', 96, 'Detection, utility'),
       ('Ordinary dispatch', '30, 40', '1', len(ordinary), 'Recommended mode'),
       ('No defense', '30, 40', '1', n_nodef, 'Accuracy reference'),
       ('Oracle exclusion', '30, 40', '1', n_oracle, 'Accuracy reference'),
       ('Honest only', '0', '1', hon.get('completed_experiments', 0), 'False removals'),
       ('Lower prevalence', '5, 10, 20', '1', low.get('completed_experiments', 0), 'Cohort minimum'),
       (r'Frozen copy ($\gamma{=}0$)', '40', '1', len(frozen), 'Role of perturbation'),
       ('Component arms', '40', '1', len(arms), 'Channels, memory'),
       ('NM-FR4 and mixed', '40', '1', len(attacks), 'Adaptive attacks'),
       ('Published attacks', '30, 40', '1', N['published_completed'], 'Fraboni, Zhu'),
       ('Heterogeneity', '0, 40', '1', len(hetero), r'Dirichlet $\alpha=0.1, 1.0$'),
       ('STD-DAGMM (Lin)', '1', '1', len(Lrows), 'Baseline validity')]
I = [r'\begin{table}[!t]\centering\footnotesize\setlength{\tabcolsep}{3.5pt}',
     r'\caption{Completed experiment sets (100 clients; 100 rounds except the 10-round Lin-setting check). Rep.: independent repetitions per setting. '
     r'Detection sets use challenge dispatch unless stated.}\label{tab:inventory}',
     r'\begin{tabular}{llcrl}\toprule', r'Set & FR (\%) & Rep. & Runs & Question \\ \midrule']
for row in inv: I.append(' & '.join(str(c) for c in row) + r' \\')
I += [r'\midrule', r'\multicolumn{3}{l}{Completed runs} & ' + str(sum(r[3] for r in inv)) + r' & \\', r'\bottomrule\end{tabular}', r'\end{table}']
write('inventory_table.tex', I)
N['inventory_total'] = sum(r[3] for r in inv)

# ---------------------------------------------------------------- Table: honest-client cost (single column, same values as v7.4)
import re
from decimal import Decimal, ROUND_HALF_UP
src = (HERE / 'generated/revision/honest_cost.tex').read_text(encoding='utf-8')
provenance.append(dict(path='generated/revision/honest_cost.tex (v7.4 main-study table)', sha256=sha(HERE / 'generated/revision/honest_cost.tex')))
C = [r'\begin{table}[!t]\centering\footnotesize\setlength{\tabcolsep}{4pt}',
     r'\caption{Honest-client cost in the main study (challenge dispatch, three seeds).}\label{tab:safety}',
     r'\begin{tabular}{llrrrr}\toprule',
     r'Setting & FR (\%) & Cases & Removed & Quar. & Withh. (\%) \\ \midrule']
prev = None
for m in re.finditer(r'^(MNIST|CIFAR-10) & (IID|Non-IID) & (\d+) & (\d+) & (\d+) & (\d+) & ([\d.]+) \\\\', src, re.M):
    ds, part, fr, cases, rem, q, wh = m.groups()
    setting = f'{ds} {part.replace("Non-IID", "non-IID")}'
    if prev and prev.split()[0] != ds: C.append(r'\midrule')
    C.append(f"{setting if setting != prev else ''} & {fr} & {cases} & {rem} & {q} & {Decimal(wh).quantize(Decimal('0.1'), ROUND_HALF_UP)}" + r' \\')
    prev = setting
assert sum(1 for l in C if l.endswith(r' \\') and not l.startswith('\\')) == 8, C
C += [r'\bottomrule\end{tabular}',
      r'\par\smallskip\parbox{\columnwidth}{\scriptsize Client-cases pooled over FR1--FR4 and three seeds. Quar.: honest client-cases ever quarantined. '
      r'Withh.: active honest client-rounds excluded by challenges or quarantine, counted once. Supplementary Table~S2 gives attack-level means and ranges.}',
      r'\end{table}']
write('honest_cost_table.tex', C)

# ---------------------------------------------------------------- run inventory and provenance
records = list(ordinary.values()) + list(frozen.values()) + list(arms.values()) + list(attacks.values()) + \
          [o for o in published.values() if o] + hetero
with (OUT / 'runs.csv').open('w', newline='', encoding='utf-8') as h:
    cols = ['batch', 'id', 'dataset', 'split', 'attack', 'share', 'arm', 'alpha', 'n_fr', 'removed', 'honest_removed', 'missed',
            'completion', 'accuracy', 'withheld', 'honest_quarantined']
    w = csv.DictWriter(h, fieldnames=cols, extrasaction='ignore'); w.writeheader(); w.writerows(records)
queue = {}
for b in ['review2_01_honest_seed42', 'review2_02_low_share_seed42', 'review2_03_passive_seed42', 'review2_07_passive_fr30_seed42',
          'review3_00_analysis_seed42', 'review3_00b_lin_validation_seed42', 'review3_01_perturbation_control_seed42',
          'review3_02_components_seed42', 'review2_05_published_attacks_seed42', 'review3_03_attacks_seed42',
          'review3_04_heterogeneity_seed42', 'review3_05_gamma_sweep_seed42', 'review2_04_oracle_seed42', 'review2_06_heldout_multiseed_last']:
    st = status(b); queue[b] = dict(completed=st.get('completed_experiments', 0), total=st.get('total_experiments'), state=st.get('state', 'not started'))
uniq = {p['path']: p['sha256'] for p in provenance}
(OUT / 'provenance.json').write_text(json.dumps(dict(cutoff_utc=CUTOFF.isoformat(), generated_utc=datetime.now(timezone.utc).isoformat(),
    terminated_runs=[zhu40['id']], experiment_root=str(EXP),
    completed_runs_used=len(records), queue=queue, inputs=[dict(path=k, sha256=v) for k, v in sorted(uniq.items())]), indent=1) + '\n', encoding='utf-8')
(OUT / 'summary.json').write_text(json.dumps(dict(numbers=N, mixed_by_type={f'{d}_{s}': v for (d, s), v in mix.items()},
    mixed_round_by_type={f'{d}_{s}': v for (d, s), v in mixr.items()}), indent=1, default=str) + '\n', encoding='utf-8')
print(json.dumps(dict(N={k: v for k, v in N.items() if k not in ('lin', 'hetero')}, queue=queue), indent=1, default=str))
