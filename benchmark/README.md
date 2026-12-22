# Experiment 1 · Financial evidence verification

Start with [integration_tests.py](integration_tests.py). It uses invented tables and filing references to walk through generation, evidence checks, judge inputs and scoring. All tests run offline with Python 3.12 and NumPy. Keep assertions enabled and preserve file bytes. The reviewer integrity check hashes the source, and the collision observer checks a specific line in the frozen generator.

From the repository root, with the dependencies in [requirements.txt](requirements.txt) installed, run

```sh
python -X utf8 -B -m unittest discover -s benchmark -p "*_tests.py"
```

## Follow a claim

1. **Single document.** [r3_screen.py](r3_screen.py) checks the reference answer and operands. [s_faults.py](s_faults.py) constructs a control and eligible mutations. [r17_observe.py](r17_observe.py) preserves the generation paths when the original uniqueness assertion detects a collision. [r17_gate.py](r17_gate.py) assembles propagated errors and links the rendered inputs to the questions.
2. **Presentation.** [r13_dispatch.py](r13_dispatch.py) separates visible fields from audit records. For propagated errors, B includes a sentence naming the figure and C gives the answer alone. [r14_extreme.py](r14_extreme.py) and [r14_units.py](r14_units.py) handle extremum locations and units. The primary comparison pools Period and Metric errors on the combined S2 cohort in C. Magnitude errors are separate.
3. **Two filings.** [r3_xbuild.py](r3_xbuild.py) builds X scenarios from supplied facts. [r13_x.py](r13_x.py) renders the evidence and parses it for the graph. [r3_graph.py](r3_graph.py) checks whether the supplied evidence supports the calculation. It does not fetch filings.
4. **Judges.** [r4_prompts.py](r4_prompts.py) defines the prompts. [r5_batch.py](r5_batch.py) builds the M3, M4 and M4-R request dictionaries. [r9_remote.py](r9_remote.py) parses a supplied response. These functions never send requests. The recorded model settings and prices describe the original experiment.
5. **Local checks.** `r13_dispatch.offline` runs the baselines, [M5-adapted](m5_adapted.py) and, on X, M6. The optional [M5-native adapter](m5_adapter.py) requires a separately supplied, hash-matched F024 installation. It runs only with `include_native=True` and `FUNDAAGENT_F024_DIR` set to the matching source directory. The original F024 implementation is excluded.
6. **Routing and scoring.** In [r17_results.py](r17_results.py), `add_routes` uses the M4 verdict only when M5-adapted on S or M6 on X returns `INSUFFICIENT`. `make_table` calls the [registered hypothesis tests](r17_hypotheses.py). [r17_secondary.py](r17_secondary.py) computes the secondary analyses. The paired intervals resample companies. The scoring examples use synthetic verdicts.

[Provenance](PROVENANCE.md) records original and packaged file hashes. The integration tests are new. Archive orchestration, individual verdicts, evidence packets and external reviewer sources are excluded. The [published summaries](../results/) alone do not contain the observations needed to recompute the company-level intervals.
