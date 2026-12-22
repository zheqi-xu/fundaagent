# Dataset preparation

[sources.json](sources.json) records the upstream Git trees, file paths, SHA-256 digests and split checks. Obtain the annotations from the original projects under their respective terms.

| Key | Source | Local preparation |
| --- | --- | --- |
| `fb` | [FinanceBench](https://github.com/patronus-ai/financebench) · CC BY-NC 4.0 | Check excerpt locations, rebuild the S1 company split and compare each partition to its recorded digest. |
| `fin` | [FinQA](https://github.com/czyssrs/FinQA) | Rebuild the issuer-stratified numeric test sample and its complement. Check both partitions and their ordered union before tallying screen outcomes. |
| `tat` | [TAT-QA](https://github.com/NExTplusplus/TAT-QA) | Identify training questions with supported derivations and traceable operands before issuer exclusions. |

## Offline checks

Run from the repository root with Python 3.12. The tests use invented records and simulated downloads.

```sh
python -X utf8 -B -m unittest discover -s data -p "*_tests.py"
```

## Optional data acquisition

Only `download.py` requires network access and the `curl` executable. It checks file sizes, Git object IDs and SHA-256 digests. It requests annotation files and tree metadata, leaving the underlying reports upstream. Use new destination directories outside the checkout. The following examples show the command syntax. The packaging tests did not contact upstream services.

```sh
python -X utf8 -B data/download.py ../fundaagent-raw fb fin tat
python -X utf8 -B data/prepare.py ../fundaagent-raw ../fundaagent-index fb fin tat
```

Select any subset of keys in both commands. Keep Python assertions enabled. Preparation writes ID lists and aggregate counts to the second directory. It stops on a digest mismatch. In the FinQA inventory, `primary` denotes the original draw. The revision 17 primary analysis uses the combined draw and extension after the registered checks.

The inventories stop before model evaluation. Exact training membership also requires the issuer crosswalk, exclusions and anonymous group assignments, which are excluded from this release. The two-filing track uses separately prepared facts. See the [synthetic X example](../benchmark/integration_tests.py) for their input structure.

The preparation scripts are packaging utilities. [splits.py](splits.py) retains the original in-memory split logic. The `versions` entries in [sources.json](sources.json) identify the source programs and records used for these checks.
