# Results and denominators

For an English summary of the headline tables, see [RESULTS.md](RESULTS.md).

## [Experiment 1 · Verification methods](revision17_final_with_limits.md)

[Aggregate JSON](revision17_final.json) · [Error heatmap](revision17_heatmap.svg) · [Study design](revision17_execution.md) · [Power simulation](revision17_power.md)

The primary S2 comparison uses 264 propagated Period or Metric errors and 184 matched controls from 38 companies. These are 448 scoring links to 445 distinct model inputs. Token savings use distinct inputs. The statement of the figure is present in B and omitted in C. M5-adapted rejected 131 of the 264 errors and could not verify 133. Neither outcome released a claim. H2 met its threshold. H1 and H3 missed theirs.

The [development review](../protocol/records/revision15_inventory.md#L130) estimated 4.55% label errors among 655 eligible controls. The estimate uses 9 confirmed errors in the first 30 reviewed controls and 1 in a random 30 of the remaining 625. One further issue in the first group involved the generated explanation. It did not count as a source-label error. The estimate applies to development controls only.

## [Experiment 2 · Learned verifier](e2_r10_report.md)

[Aggregate JSON](e2_r10_registered.json) · [CPU timing](e2_r10_latency.json) · [Model freeze](../protocol/freeze/H2-B91/manifest.json)

The frozen manifest records 18,210 training claims and three seeds. The primary comparison used 765 pairs from 87 companies. The estimated ranking gain was 14.31 percentage points, meeting the registered threshold. At seed 2419 the estimate was +0.33 points with a 95% interval from −2.98 to +4.32. This seed did not demonstrate a reliable gain. The wrong-row subgroup accounted for 501 pairs. The 264 answer-only pairs had a smaller gain with an interval crossing zero.

The markdown reports preserve the original study language. These aggregates allow checks of the published counts, decisions and rounding. Recomputing company-clustered intervals requires per-example verdicts, predictions and grouping keys, which are excluded.
