# Fellegi-Sunter scorer in shadow: report

Recommendation: **do not switch.** Keep the rules as the decision-maker, keep
the scorer in shadow, and try it next as a ranking source for REVIEW
suggestions. It cannot yet map onto the outcome policy at the error targets.

## What ran

`scripts/fs_shadow.py` runs `src/fs_scorer.py` beside `process_complaints`.
It changes no shipped outcome. Regenerate every file in this folder with:

```bash
PYTHONPATH=. .venv/bin/python scripts/fs_shadow.py --out-dir docs/fs_shadow \
    --decisions PAIRS_TRAIN.csv PAIRS_HELD_OUT.csv
```

The decision files come from `scripts/export_labelled_pairs.py`. The scorer
compares each complaint with its candidates on seven features: name
similarity, token rarity, house number, street, quadrant, suite and source.
The rules compute these features with the same helpers. The model is fitted
with numpy rather than Splink, so this step installs nothing.

## Fitting

Free expectation-maximisation found the wrong latent class. Its candidate
pool mixes name candidates with every business on the entered block, so EM
separated "same address" instead of "same business". A good name then counted
*against* a match. With `--free-em --pairwise`, that model resolves none of
the 200 Tier A complaints at the error target.

The shipped fit anchors two parameters and lets EM learn only m:

- u, the non-match distribution, comes from 20 random registry rows per
  complaint, which are almost all non-matches.
- The prior is fixed at complaints ÷ candidate pairs (0.068), because a
  complaint names at most one business.

A complaint's candidates then compete under that one-match constraint: a
candidate's probability is its odds over one plus the sum of all candidates'
odds. Two equal candidates therefore split the probability, as a chain with
several branches should.

The fitted weights, in log2 Bayes factors, are in `model.json`. Name and
rarity carry the model: a name at or above 85 is worth about +10 bits, and a
token held by three or fewer registry rows about +9.5. A house-number match is
worth +7.7, but a mismatch costs only −0.8. That leniency is the weakness
behind the scorer's confident wrong answers.

## Results

Thresholds were set on Tier A for 1% wrong among auto-resolved complaints and
at most 5% of resolvable complaints at NO_MATCH. Tier A is therefore in-sample
for the thresholds. The 15 reviewer decisions never touched them.

| | Rules | Scorer |
|---|---|---|
| Tier A correct (200) | 200 | 63 |
| Tier A auto-resolved | 124 | 6 |
| Tier A wrong-merge | 0 | 0 |
| Tier A missed-merge | 0 | 118 |
| Decisions correct (15) | 2 | 0 |
| Decisions: top candidate is the reviewer's pick | – | 4 |

The two policies disagree on 137 Tier A complaints, all listed in
`disagreements.csv`. The rules are right on all 137.

The scorer's *ranking* is far better than its *decisions*. Its top candidate
is the expected business on 108 of the 124 resolvable complaints (87%). The
thresholds fail because Tier A's 76 REVIEW and NO_MATCH rows include near-ties
that the scorer rates as confidently as true matches. So `t_high` must sit at
0.9999999, where only 6 complaints clear it.

## Calibration

`calibration.csv` and `calibration.svg` compare predicted and observed match
rates over the Tier A pairs whose truth is known. The scorer is roughly
calibrated where most pairs fall:

- Below 0.01: 1,348 pairs, predicted 0.0004, observed 0.005.
- 0.01 to 0.05: 100 pairs, predicted 0.020, observed 0.020.
- At or above 0.99: 79 pairs, predicted 0.9987, all of them matches.

The middle bins hold 7 to 41 pairs each, so their gaps are noise.

## What a switch would need

- **Tier B.** This scorer produces complaint-to-registry decisions, not the
  complaint clusters that Tier B scores. Tier B is therefore unmeasured, and
  the switch rule requires it.
- **Held-out decisions.** Only 15 real decisions exist, all positive. They
  come from complaints a reviewer had to correct, which is why the rules get
  only 2 right. That sample cannot support a switch in either direction.
- **An ambiguity feature.** The scorer's gap is ambiguity, which the rules
  model and a pairwise model cannot. The next useful experiment feeds the
  scorer's ranking into REVIEW suggestions. There, 87% top-1 is useful and no
  threshold is needed.
