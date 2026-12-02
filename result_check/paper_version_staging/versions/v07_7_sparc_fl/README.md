# SPARC-FL v7.7: complete-evidence version with one name per configuration

**SPARC-FL: Statistical Peer Auditing with Repeated Confirmation for Free-Rider Detection in Federated Learning.** It succeeds v7.6, which stays unchanged in
`../v07_6_sparc_fl/`.

### Editorial pass (2 Dec 2026)

- **Title.** New title (above). The old title, "...Using Only Returned Models", is
  gone.
- **Tables.** Every main and supplementary table now has a one-line formal title,
  with the details in its table note. Every dash and abbreviation is defined. Headers
  are written out (for example "Ever quarantined" and "Withheld (%)"). "non-IID" is
  spelled the same way everywhere.
- **Citations.** Three statements that had no reference now cite one: the MAD
  normalization (Rousseeuw and Croux, 1993), the Dirichlet non-IID partition (Hsu
  et al., 2019) and PyTorch (Paszke et al., 2019). The challenge idea now cites the
  canary and test-task detectors. References with more than six authors use
  "et al.", following IEEE style.
- **Accuracy of statements.**
  - The timing is reported as an average measured with SPARC-FL-C.
  - The α = 0.1 comparison now states that the honest-only federation has 100
    honest clients and the FR3 run 60.
  - The STD-DAGMM fitting time is given as 126 to 128 s.
  - Table V states that its "±" values are sample standard deviations over three
    repetitions, which I checked against the per-run data.
- The Discussion was tightened to keep the paper at 12 pages.
- **Title (user's choice):** "SPARC-FL: Statistical Peer Auditing with Repeated
  Confirmation for Free-Rider Detection in Federated Learning".
- **Reviewer (Azom) items restored.** v7.5 had these and v7.6 dropped them:
  - the definition of "lightweight";
  - the server-only cost share (87.8% and 89.2% of checking plus aggregation,
    about 7 and 8 times aggregation), replacing the "<1% of computation" claim in
    the abstract and contributions;
  - the note on the client diagnostic evaluation stage;
  - the note on the 8.95 s CIFAR-10 training gap;
  - the honest-only interval, now [0, 0.37] over eight federations;
  - the cosine-threshold argument;
  - the collusion argument, which favours SPARC-FL;
  - "non-adaptive" and the ten-suspect minimum in the abstract.
- **Figure moved.** The honest-error figure moved to the supplement (Fig. S6) to
  keep 12 pages. The supplement figures from the SPARC-FL-C runs are now labelled
  SPARC-FL-C.

- [Main paper PDF](paper_v7_7.pdf) (12 pages) and [LaTeX source](paper_v7_7.tex)
- [Self-contained PDF](paper_v7_7_all_in_one.pdf) and [source](paper_v7_7_all_in_one.tex)
- [Appendix](paper_v7_7_supplement.pdf) (8 pages, Tables A1–A8, Figures A1–A6; file name kept for the build scripts)
- [Response to the reviewer](response_to_reviewer.pdf) (4 pages). It addresses M1–M6 and the minor comments, with a summary of resolved and open items. The original review is in [peer_review_azom.md](peer_review_azom.md).

## What changed from v7.6

- **Two named configurations.** The proposed method, **SPARC-FL**, audits ordinary
  training rounds. Its earlier design, which audits with perturbed copies of the
  global model and discards the responses, is now called **SPARC-FL-C**. It is
  defined in Section IV-E as a controlled alternative. The abstract, introduction
  and conclusion focus on ordinary-round SPARC-FL. The matched comparison in
  Section V-F reports 11–18.5% honest-response withholding with the challenge
  design and equal removals in the 32 tested settings. Every table, figure caption and the experiment
  inventory now state which configuration produced them. "Ordinary/challenge
  dispatch" and "main grid" no longer appear in the main paper; the validator
  enforces this.
- **Complete evidence.** The evidence cutoff moved to 1 Dec 2026 12:00 UTC.
  - The CIFAR-10 IID oracle runs fill the last "--" cells of the accuracy table, so
    every setting now has an honest-only reference. The largest SPARC-FL shortfall
    against the oracle is now 0.50 points (was 0.35 over three settings).
  - The 32-run challenge-strength (γ) sweep is reported as Supplementary Table S8.
  - The experiment inventory (Table III) lists the configuration of every set,
    356 runs in total.
  - Not included: the held-out repetitions (`review2_06`, unfinished) and the
    deferred published-attack runs.
- **Writing.**
  - No semicolons in prose, captions, table notes or algorithm steps
    (`prose_check.py`, called by the validator).
  - Moderate tone: "cheap", "essentially" and "invisible" are gone.
  - Detection reports SPARC-FL first. The three-repetition grid follows as a
    measure of variation between repetitions.
  - Contributions are sharper, and are followed by one sentence on where the
    method fails.
- **Figure 3a** shows SPARC-FL (both slots carry the ordinary model) and names the
  variant in one line.

## Build

On the experiment machine, from this directory (PowerShell 7):

```powershell
$env:SPARC_EXPERIMENT_ROOT = 'E:\New Projects\Mitigating-Free-Rider'
python refresh_v77_evidence.py      # regenerates generated/v77/ from runs completed before the cutoff
./build.ps1 -SkipFigures            # paper and supplement
latexmk -pdf -outdir=build response_to_reviewer.tex
./export.ps1                         # writes paper_v7_7_all_in_one.tex
New-Item -ItemType Directory -Force build/isolated; Copy-Item paper_v7_7_all_in_one.tex build/isolated/
# compile it there with latexmk -pdf, copy the PDF back, then:
python validate_revision.py          # writes VALIDATION.json
```

The cutoff is set in `refresh_v77_evidence.py` (`SPARC_EVIDENCE_CUTOFF`). Figures
are compiled separately (`build.ps1` without `-SkipFigures`, or `pdflatex` on
`figures/*.tex`).

### Zhu attack removed (2 Dec 2026)

The reviewer did not ask for Zhu's scaled-delta attack, so both Zhu runs are
removed from the paper, Table XIII, Fig. 6, the experiment inventory and the
letter, at the author's request:

- the 30% run (27/30 removed);
- the 40% run, which diverged and was terminated at round 74.

Zhu et al. stay cited in Related Work as prior literature. The evidence script
now reads only the Fraboni runs of the published-attack phase (134 runs used).

### Abstract and variant framing (2 Dec 2026, evening)

- **Abstract.** It presents only SPARC-FL:
  - 100% recall and precision in 32 settings;
  - accuracy within 0.50 points of the honest-only reference, against up to 2.73 points lost without defense;
  - checking at 0.22 s and 0.79 s per round, about 98% less than STD-DAGMM.
- **Third contribution.** Now "Low measured cost".
- **Section IV-E.** Now "An Evaluated Alternative: Perturbed Audit Models".
  - The variant was motivated by collusion and replay.
  - The matched comparison did not justify it, so it is kept as an ablation.
- **Early mentions removed.** SPARC-FL-C is no longer named in Fig. 3a, the aggregation rule or the notation table. Fig. 3b points forward to Section IV-E.

### Supplement renamed to Appendix (2 Dec 2026)

- The supplement is now titled "Appendix". Its sections, tables, figures and algorithms are numbered A1, A2, and so on, and the paper and letter cite them that way.
- The intro no longer lists the generated-file paths.
- **Layout.**
  - Forced float flushes were removed and float placement was loosened.
  - Float-only pages now start at the top.
  - The appendix went from 12 to 8 pages without changing any content.
