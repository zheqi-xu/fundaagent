# Experiment 2 · Evidence use by a learned verifier

The primary comparison tests whether the same verifier ranks a correct claim above an error more often with the original evidence than with evidence from another company. The scorer pairs the two views within each seed, averages the three seed effects and resamples companies together across views and seeds.

## Offline checks

From this directory, use Python 3.12 and a clean virtual environment with the dependencies in `requirements.txt`. For the CPU checks, select a CPU build of PyTorch. Keep Python assertions enabled.

```sh
python -B -X utf8 -m unittest discover -v
```

The checks use invented records, a character encoder for the packing tests and an in-memory, randomly initialized one-layer DeBERTa for the CPU forward pass. They include the registered statistical self-checks. They do not download a model, run training or recompute the historical scores.

## Code map

| Step | Entry point | Inputs and behavior |
| --- | --- | --- |
| Prepare | `formal_data.encode_training` | Receives a validated archive and its matching audit map. Only FinQA contributes training examples. The validation set includes FinQA and TAT-QA. The filter drops positive examples with a confirmed missing operand after cropping. |
| Pack | `evidence.Encoder.pack` | Uses the visible citation, headers and unit rows, adjacent rows and then remaining context within a 512-token budget. Audit labels and operand locations do not determine the selected rows. |
| Train | `formal_worker.py` | Original GPU worker. The two slots run independent seeds 2417 and 2419, and 2418, respectively. It uses three epochs, a learning rate of 0.00001, a weighted binary classification loss and an effective batch size of 16. |
| Select | `h2_preregistered.threshold` | Selects a threshold per seed on full validation inputs. `h2_threshold_verify.py` checks the grid and the tie rule. |
| Perturb | `formal_inference.pack_views` | Constructs full, claim-only, mismatched-evidence and claim-text-only views locally. The last view removes the leading row citation. The shuffled donor must be from another company and question. |
| Infer | `r10_cpu_only.schema`, `formal_inference.infer` | The inference boundary accepts only visible fields and a random identifier. Identical input sequences share computation, with results restored to every ID within each seed. |
| Score | `h2_preregistered.paired` | Pass the company group per pair and a dictionary keyed by integer seed. The four columns per pair are full positive, full negative, shuffled positive and shuffled negative. A tie earns half credit. |
| Diagnose | `h2_seed_diagnostic.py`, `h2_citation_secondary.py`, `h2_release_secondary.py` | Per-seed diagnostics, wrong-row citation tests and threshold-based release rates. |

The original training worker expects a mounted training array, counts and a SHA-256 supplied by the caller in a Tesla T4 job. Its explicit `fetch` mode retrieves a pinned public model from Hugging Face. It contains no account configuration or upload client. Training used PyTorch 2.11.0 with CUDA 13.0 and NumPy 2.1.3. The local requirements target CPU inspection and tests. The original vocabulary, weights, archives, predictions, row-level labels and private orchestration are excluded. The public aggregates alone cannot regenerate paired intervals.

## Source integrity

The source snapshot is `e2e2ffb60848af5ffef3097cc3536f68042e4ed8`. The training worker, four-view inference core, evidence encoder and all five `h2_*` modules are byte-for-byte copies. The following extracts preserve the computation while omitting local paths and private run management.

公开版已遮盖路径，原文件 SHA-256 为下表所列值。

| Original file | Original SHA-256 | Retained portion |
| --- | --- | --- |
| `formal_check.py` | `172c2ea6cabb4f1fe2fdbfc25cc6c2e8c71f52ce32fb5b68138fa0069adc833a` | CPU loading and scoring functions |
| `formal_data.py` | `4922936f036d752a093fef8926534c8a671765f2ed23a3237c689ab46a6e0e82` | Schema, archive and change checks, and the encoding loop extracted into a function that returns arrays in memory |
| `r9_preflight.py` | `c28379b4b7ed5ec40b337da9016cc9f38221234d0c5d2c57ea4f4c2d8522802b` | Two integrity constants imported into `formal_data.py` |
| `r10_cpu_only.py` | `616e809b5e5013177b761d1c5befa43b465be4ad9e1571f0d101744a8e455bc4` | Input validation, packing, deduplication and synthetic input check |
