# SPARC-FL v7.5: ablation and stress-test revision

**SPARC-FL: Statistical Peer Auditing with Repeated Confirmation for Free-Rider
Detection in Federated Learning.** It succeeds v7.4.

- [Main paper PDF](paper_v7_5.pdf) (14 pages) and [LaTeX source](paper_v7_5.tex)
- [Self-contained PDF](paper_v7_5_all_in_one.pdf) and [source](paper_v7_5_all_in_one.tex)
- [Supplement](paper_v7_5_supplement.pdf) (8 pages)
- [Response to the reviewer](response_to_reviewer.pdf) (5 pages), covering every point
  of the original review (M1–M6 and the minor comments)

## What changed from v7.4

- New results, all from completed seed-42 runs with unchanged detector settings:
  ordinary versus challenge dispatch at 30% as well as 40% (32 settings), the
  frozen unperturbed-challenge control (16), the norm-only, profile-only,
  sendback-only and no-memory arms (64), norm-matched FR4 and mixed strategies (8),
  three completed published-attack runs (Fraboni 30/40%, Zhu 30%), two
  heterogeneity runs at Dirichlet alpha 0.1, the STD-DAGMM check in Lin et al.'s
  setting and the 100/500/1,000-client scaling test.
- The paper is reorganized around what drives detection (Sections V-E and V-F) and
  where it fails (V-G and V-H). The abstract and conclusion report the failures:
  norm-matched FR4 evades removal in 3 of 4 settings, the MNIST mixture evades it
  except for FR1, and the Zhu 40% run diverged without detection.
- Ordinary dispatch is the recommended configuration.
- New tables: II inventory, V dispatch at both prevalences, VI ablations, VIII
  heterogeneity, IX attacks, XI Lin-setting STD-DAGMM, XIII scaling. New figures:
  6 (withheld work by mode and prevalence), 7 (ablation losses by attack), 8
  (removal timelines under the attack set). Fig. 3 was redrawn without empty space.
- Layout: no blank columns or half-empty pages. Time-to-target, timing phases,
  completion rounds, the process-cost table, the norm-matching replay and the
  geometry grids moved to the supplement (Figs. S1–S5, Tables S5–S6).
- One closing paragraph (Section VII-E, "Experiments in progress") lists the
  registered runs not complete at the cutoff. This is the only place where
  progress language is allowed; `validate_revision.py` enforces it.

The Zhu 40% run is reported as terminated (stopped at round 74 on a non-finite
response): a row in Table IX and a marker in Fig. 8.

The evidence cutoff is fixed at 26 Nov 2026 13:29 UTC inside
`refresh_v75_evidence.py`, so a rebuild reproduces the same runs. Runs that finish
later are ignored until `SPARC_EVIDENCE_CUTOFF` is moved.

## Build

From this directory, with the experiment checkout in `SPARC_EXPERIMENT_ROOT`:

```powershell
$env:SPARC_EXPERIMENT_ROOT = 'E:\New Projects\Mitigating-Free-Rider'
python refresh_v75_evidence.py      # regenerates generated/v75/ from completed runs only
./build.ps1 -SkipFigures            # paper and supplement
latexmk -pdf -outdir=build response_to_reviewer.tex
./export.ps1                         # then compile paper_v7_5_all_in_one.tex in build/isolated/
python validate_revision.py          # writes VALIDATION.json
```

`refresh_v75_evidence.py` reads only runs whose `run_config.json` records the full
horizon and hashes every input into `generated/v75/provenance.json`; the validator
fails if any of those inputs later changes. Main-grid evidence (96 runs) is reused
unchanged from v7.4. When the heterogeneity phase finishes, rerun the refresh script with a later
`SPARC_EVIDENCE_CUTOFF`, then update the paragraph "Stronger heterogeneity" in
Section V-G, the evidence-cutoff dates and the response.
The two geometry grids in `generated/` were switched to full-width floats for the
two-column supplement; their data are unchanged.
