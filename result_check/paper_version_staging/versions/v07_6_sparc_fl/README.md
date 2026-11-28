# SPARC-FL v7.6: lightweight-detection rewrite

**SPARC-FL: Lightweight Free-Rider Detection in Federated Learning Using Only
Returned Models.** It succeeds v7.5, which stays unchanged in
`../v07_5_sparc_fl/`.

- [Main paper PDF](paper_v7_6.pdf) and [LaTeX source](paper_v7_6.tex)
- [Self-contained PDF](paper_v7_6_all_in_one.pdf) and [source](paper_v7_6_all_in_one.tex)
- [Supplement](paper_v7_6_supplement.pdf)
- `response_to_reviewer.tex` is still the v7.5 letter and has not been
  updated for this version.

## What changed from v7.5

The experiments and detector are unchanged. The paper is rewritten around its
goal, lightweight free-rider detection, instead of around the question of
whether perturbed audit models matter.

- **Framing.** Title, abstract, introduction and contributions present
  SPARC-FL as a response-only detector that keeps accuracy and costs almost
  nothing. Ordinary dispatch (the global model in every audit slot) is the
  method; challenge dispatch is an evaluated variant, and the reviewer's
  question about it is answered by one ablation ("Perturbed audit models are
  unnecessary").
- **Accuracy claim.** New Table `tab:accuracy` compares SPARC-FL (ordinary
  dispatch) with no-defense FedAvg and with an oracle that excludes every free
  rider before training. The oracle never aggregates a free rider, so one run
  covers all four strategies.
- **Cost claim.** Checking time is stated as a share of per-round computation
  (0.58% and 0.89%) and against STD-DAGMM (75 and 54 times faster, about 98%
  less), together with detector state and communication.
- **No seed values.** The setup states once that the main grid has three
  independent repetitions and the other sets one run per setting. Captions and
  text no longer name seeds; `validate_revision.py` rejects any seed wording in
  the main paper.
- **No progress language.** The "Experiments in progress" paragraph is gone;
  only completed runs are reported.
- **Structure.** Detection, accuracy, server cost, honest-client impact, what
  drives detection (ablations), robustness and limits, and comparison with
  simpler and learned detectors. Limitations are collected in Section VII.
- Dropped from the main paper: the no-defense timing table, the accuracy
  trajectory figure and the dispatch withholding figure (their content is in
  Tables `tab:accuracy` and `tab:passive`).

### Second pass (29 Nov 2026)

- The abstract and contributions lead with the ordinary-dispatch result
  (every free rider removed, no honest client). The three-repetition main
  grid is reported separately as a challenge-dispatch result. The abstract
  gives no raw counts, seeds or failure list, and contains no semicolons.
- Contributions are now three: the detector, removal with accuracy kept, and
  measured cost. The ablations are evaluation, not a contribution.
- The method section defines slots A and B as labels on rounds of a cycle,
  not single rounds. Under ordinary dispatch a slot's peers answer up to
  five successive global models (`server/v15_protocol.py`,
  `build_schedule` and `measurements`). The challenge-dispatch equation
  moved to the experimental setup.
- Claims narrowed: the oracle is an honest-only reference, not a bound.
  Accuracy is stated "where one was available". The norm/profile ablation
  is described as a trade-off. The one-round median/MAD comparison is
  stated as a snapshot comparison only.

## Build

On the experiment machine, from this directory:

```powershell
$env:SPARC_EXPERIMENT_ROOT = 'E:\New Projects\Mitigating-Free-Rider'
python refresh_v76_evidence.py      # regenerates generated/v76/ from completed runs only
./build.ps1 -SkipFigures            # paper and supplement
latexmk -pdf -outdir=build response_to_reviewer.tex
./export.ps1                         # then compile paper_v7_6_all_in_one.tex in build/isolated/
python validate_revision.py          # writes VALIDATION.json
```

The evidence cutoff is set in `refresh_v76_evidence.py`. The oracle reference
for CIFAR-10 IID was not complete at the cutoff, so its rows show "--" and the
accuracy numbers in the text cover the other three settings. After those runs
finish, move `SPARC_EVIDENCE_CUTOFF` and rebuild: the table and the macros in
`generated/v76/numbers.tex` update automatically.
