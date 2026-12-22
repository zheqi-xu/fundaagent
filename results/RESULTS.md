# Results in English

These tables translate the headline numbers from the original reports for [Experiment 1](revision17_final_with_limits.md) and [Experiment 2](e2_r10_report.md), which are kept in their original Chinese. Brackets are 95% intervals from a company-clustered bootstrap with 1,000 resamples. Differences are in percentage points (pp).

## Experiment 1: verification methods

Primary analysis: 264 propagated Period and Metric errors and 184 correct claims, from 183 questions and 38 companies. Each claim states only its final answer.

| Method | Errors released | Correct claims released |
| --- | --- | --- |
| M3 LLM judge | 10/264, 3.79% [0.00, 8.96] | 163/184, 88.59% [81.90, 93.01] |
| M4 LLM judge with checklist | 14/264, 5.30% [1.52, 9.56] | 163/184, 88.59% [82.35, 93.39] |
| M5-adapted deterministic verifier | 0/264, 0.00% | 85/184, 46.20% [30.93, 59.42] |
| M7 cascade | 12/264, 4.55% [1.52, 7.96] | 161/184, 87.50% [80.82, 93.21] |

M5-adapted explicitly rejected 131 of the 264 errors and could not verify the other 133. Neither verdict releases a claim. Of the 19 distinct errors that M3 or M4 released, it rejected 2 and could not verify 17.

### Pre-registered hypotheses

| Hypothesis | Registered criterion | Result | Verdict |
| --- | --- | --- | --- |
| H1 | M5-adapted releases fewer errors than M3 and than M4; both upper bounds below 0 | vs M3 −3.79 [−8.96, 0.00]; vs M4 −5.30 [−9.56, −1.52] | Not supported |
| H2 | M3 and M4 release more correct claims than M5-adapted; both lower bounds above 0 | M3 +42.39 [+30.58, +56.04]; M4 +42.39 [+31.58, +55.10] | Supported |
| H3 | M7 uses fewer tokens than M4, with the correct-release lower bound above −5 and the error-release upper bound at most +2 | Token saving 49.20% [34.51, 62.40]; correct −1.09 [−5.26, +2.22]; errors −0.76 [−2.15, 0.00] | Not supported |

The primary sample was enlarged from 56 errors and 42 correct claims after screening and before any test call. The original sample gives the same three verdicts.

### Naming the figure

The same errors were shown again with one added sentence stating the figure the claim used.

| Method | Errors released, answer only | Errors released, figure named |
| --- | --- | --- |
| M3 LLM judge | 10/264 | 0/264 |
| M4 LLM judge with checklist | 14/264 | 0/264 |

### Claims that span two filings

206 questions and 633 errors from 26 US and 4 China A-share companies.

| Method | Errors released | Correct claims released |
| --- | --- | --- |
| M6 Evidence Graph | 0/633 | 206/206 |
| M3 LLM judge | 0/633 | 205/206 |
| M4 LLM judge with checklist | 0/633 | 203/206 |
| M5-adapted, single document | 182/633 | 167/206 |

### Model drift

Each judge repeated 100 development inputs during the test run. M3 agreed with its earlier verdict on 94 and M4 on 90. Both fall below the registered 95% line and are flagged as possible drift.

## Experiment 2: a learned verifier

Pairwise ranking accuracy gives one point when the correct claim scores above its matched error, half a point for a tie (absolute difference below 0.000001) and zero otherwise. The blind test has 765 pairs from 537 questions and 87 companies.

**Registered hypothesis: supported.** True evidence beat evidence from another company by +14.31 pp [+12.14, +16.48], averaged over three seeds.

| Seed | True evidence | Mismatched evidence | Difference, pp |
| --- | --- | --- | --- |
| 2417 | 85.88% | 65.88% | +20.00 [+16.77, +22.75] |
| 2418 | 85.49% | 62.88% | +22.61 [+19.26, +26.02] |
| 2419 | 67.25% | 66.93% | +0.33 [−2.98, +4.32] |

| Error type | Pairs | True evidence | Mismatched evidence | Claim only | Difference, pp |
| --- | --- | --- | --- | --- | --- |
| Wrong-row citation | 501 | 88.66% | 68.73% | 63.41% | +19.93 [+16.71, +22.90] |
| Metric, answer only | 143 | 69.70% | 65.27% | 71.79% | +4.43 [−0.0049, +10.49] |
| Period, answer only | 121 | 53.44% | 50.69% | 51.52% | +2.75 [−5.56, +10.86] |
| Period and Metric combined | 264 | 62.25% | 58.59% | 62.50% | +3.66 [−1.55, +8.64] |

A rule that only looks at row numbers scores 69.46% on wrong-row citations. On the 302 pairs where that rule cannot decide, true evidence still adds +29.75 pp [+25.59, +33.29].

Used as a release gate at its validation threshold, the model releases 41.74% of errors on average, against 3.14% for M3 and 3.40% for M4 on the same 1,450 records. It is a ranking model, not a replacement for review.
