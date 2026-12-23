# Experiment — basis

Why the rules in [SKILL.md](SKILL.md) hold, and the sources behind them, by SKILL.md step.
Nothing here is a step a run must follow; the rules themselves stay in SKILL.md.

## 4. The sample threshold

Worked example, R3: σ = 2, δ = 1.5 → 16·4/2.25 = 28.4 → 29, plus one → 30 per arm.

- **R2**: zero failures in n independent runs bound the failure rate by 1 − 0.05^(1/n), about 3/n
  ([Eypasch et al. 1995](https://pmc.ncbi.nlm.nih.gov/articles/PMC2550668/)).
- **R3**: Lehr, "Sixteen S-squared over D-squared", Statistics in Medicine 11:1099–1102, 1992. The
  added run (two pairs when paired) and the floors come from an exact power calculation: alone, the
  rule stays under 80% below about 50 per arm.
- **R4**: the same equation with the variance p̄(1 − p̄), and its 10–100 range: van Belle,
  "Statistical Rules of Thumb", 2nd ed., chapter 2.
- **R5**: the inflation factor for a small pilot:
  [Whitehead et al. 2016](https://pmc.ncbi.nlm.nih.gov/articles/PMC4876429/).
- **R7**: [Bowyer, Aitchison and Ivanova](https://arxiv.org/abs/2503.01747), on LLM evals with few
  data points.

The full derivations are three research notes of 2026-12-07, not published: `experiment-sample-threshold-rule`, `experiment-sample-threshold-open-rows` and
`experiment-sample-threshold-two-sample-16`.

## 9. Verdict and check

The overclaim check: The press looks for results the hypothesis does not explain; this check
looks the other way, for an answer that says more than the run allows.

Why step 9's first case reads `class_switch` too: a run demoted with `exp exploratory` is the one
most likely to be written up as confirmed.

Step 9's rule for a run with no `judgement.cost` is stricter than the press on purpose: nothing
shows the run was cheap.

## Design decisions

The scripts' comments name these by their code. The numbers have gaps: a decision no script names is
not listed.

- **D1** A timeout is a status, not a verdict: nothing that asks for a verdict counts it. One
  extension per run, with a reason; a later verdict supersedes a timeout.
- **D2** The criterion's hash and the class are written when the run starts. A confirmatory run with
  no criterion is refused; a switch to exploratory is for good.
- **D3** The repo's manifest lists the least a record must hold; more is allowed. An empty channel is
  a marker, never a missing file. A dirty tree is flagged, not refused.
- **D4** The wrapper does not stand in the way of a launch: a human-started run is not refused over
  limits, and when a store fails the data is kept on the device and the wrapper says so.
- **D5** Where each channel goes is the repo's setting, not the layer's.
- **D6** A store is checked before it is written to, and a stored channel is re-checked when the run
  is looked up, not on a schedule.
- **D7** The judgement is fields in the record, not questions to the user; when a confirmatory or
  costly run leaves "unexplained" empty, a fresh-context agent looks for what was missed.
- **D8** A channel is scanned for secrets before it leaves the device; one that cannot be scanned
  stays, and the recorded hash is of the stored, redacted bytes.
- **D9** A question has one registered key, a new key is shown the nearest ones first, and a re-run
  needs a reason.
- **D10** A robot run, or one above the cheap limit, cannot be smoke.
- **D14** An agent-started run is killed at the cheap limit and held to a daily and a per-key budget;
  a paid API or a shared compute host needs the owner's yes.
- **D15** One index file per run, written at the start: an in-flight one is valid.
- **D17** One check blocks, the refusal of D2; every other finding is advice. A hook that cannot run
  says so.
- **D18** Raw data is kept, within a size budget per class; a channel over it is down-sampled or
  refused, and the record says which.
