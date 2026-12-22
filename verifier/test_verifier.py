"""Offline, synthetic checks. Run from verifier/ with python -B -m unittest discover -v."""
from collections import Counter
from io import BytesIO
import json
import runpy
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zipfile

import numpy as np
import torch

from candidate_audit import visibility
from evidence import Encoder, shuffled_inputs
import formal_data
import formal_inference
import r10_cpu_only


class SyntheticEncoder(Encoder):
    """Character IDs make the crop limit deterministic without a vocabulary file."""

    def __init__(self):
        self.sp = SimpleNamespace(decode=lambda ids: "".join(chr(i - 3) for i in ids))

    def tok(self, text):
        return [ord(char) + 3 for char in " ".join(text.split())]


def example(uid, company):
    return dict(
        id=uid, question_id="q" + uid, company_group_id=company,
        question="Which sample value?", claim="[t3] Example " + uid,
        claim_cited_row_ids=["t3"],
        rows=[dict(row_id=key, doc="D", block_id="B", kind=kind, text=text)
              for key, kind, text in (
                  ("t1", "header", "Example | 2099"),
                  ("t2", "unit", "USD millions"),
                  ("t3", "row", "Sample " + uid + " | 8"),
                  ("t4", "row", "Context"),
                  ("t5", "row", "x" * 600))])


class RegisteredChecks(unittest.TestCase):
    """Execute the embedded synthetic assertions in the registered modules."""

    def test_main_statistic(self):
        self.assertTrue(__debug__, "Run tests with assertions enabled.")
        runpy.run_module("h2_preregistered", run_name="__main__")

    def test_threshold(self):
        runpy.run_module("h2_threshold_verify", run_name="__main__")

    def test_seed_diagnostic(self):
        runpy.run_module("h2_seed_diagnostic", run_name="__main__")

    def test_citation(self):
        runpy.run_module("h2_citation_secondary", run_name="__main__")

    def test_release(self):
        runpy.run_module("h2_release_secondary", run_name="__main__")

    def test_data_change_boundary(self):
        formal_data.self_check()

    def test_input_contract(self):
        with patch.object(r10_cpu_only, "Encoder", SyntheticEncoder):
            r10_cpu_only.fake()


class SyntheticPipeline(unittest.TestCase):
    def test_tiny_deberta_forward(self):
        """An in-memory random toy model exercises the actual CPU inference interface."""
        from transformers import DebertaV2Config, DebertaV2ForSequenceClassification

        config = DebertaV2Config(
            vocab_size=32, hidden_size=8, num_hidden_layers=1, num_attention_heads=2,
            intermediate_size=16, pooler_hidden_size=8, max_position_embeddings=512,
            num_labels=2, relative_attention=False,
        )
        with torch.random.fork_rng(devices=[]):
            torch.random.default_generator.manual_seed(2417)
            net = DebertaV2ForSequenceClassification(config).float().cpu().eval()
            p = formal_inference.infer(net, {"u": [1, 4, 2], "v": [1, 4, 2]})
        self.assertEqual(p["u"], p["v"])
        self.assertTrue(0 <= p["u"] <= 1)

    def test_cropping_and_labels(self):
        x = example("a", "A")
        enc = SyntheticEncoder()
        ids, trace = enc.pack(x)
        self.assertEqual(trace["kept"], [0, 1, 2, 3])
        self.assertLessEqual(len(ids), 512)
        self.assertEqual(trace["cited_text"], ["Sample a | 8"])
        self.assertEqual((ids, trace), enc.pack(dict(x, y=0, operand_row_ids=["t1"])))
        self.assertEqual(enc.pack(x, "no_header")[1]["kept"], [1, 2, 3])
        self.assertEqual(enc.pack(x, "no_unit_period")[1]["kept"], [0, 2, 3])
        self.assertNotIn("2099", enc.pack(x, "no_unit_period")[1]["visible"][0])
        self.assertFalse(enc.pack(x, "claim_only")[1]["kept"])
        self.assertFalse(enc.pack(dict(x, claim_cited_row_ids=[]))[1]["cited_text"])
        self.assertEqual(len(enc.pack(dict(x, claim="a" * 777), "claim_only")[0]), 512)
        refs = dict(operand_status="complete", operand_row_ids=["t3"],
                    operands=[dict(row_id="t3", column_index=1)])
        self.assertEqual(visibility(x, refs, {"t3"}), "retained")
        self.assertEqual(visibility(x, refs, {"t2"}), "lost_to_crop")
        self.assertEqual(visibility(x, dict(operand_status="unknown"), set()), "unknown")
        with self.assertRaises(ValueError):
            visibility(x, dict(refs, operands=[dict(row_id="t3", column_index=4)]), {"t3"})

    def test_shuffled_views(self):
        batch = [example("a", "A"), example("b", "B"), example("c", "A")]
        with patch.object(formal_inference, "Encoder", SyntheticEncoder):
            views, donors, missing = formal_inference.pack_views(batch)
            reversed_views = formal_inference.pack_views(batch[::-1])
            self.assertEqual((views, donors, missing), reversed_views)
            self.assertFalse(missing)
            self.assertEqual(set(views), {"full", "claim_only", "shuffled", "text_only"})
            for x in batch:
                key = x["id"]
                self.assertNotEqual(donors[key][0], x["company_group_id"])
                self.assertNotEqual(donors[key][1], x["question_id"])
                self.assertNotEqual(views["full"][key], views["shuffled"][key])
                self.assertNotEqual(views["claim_only"][key], views["text_only"][key])
            self.assertEqual(formal_inference.pack_views(batch[::2])[2], {"a", "c"})
            self.assertFalse(list(shuffled_inputs([dict(x, question_id="q") for x in batch], 2417)))
            with self.assertRaises(ValueError):
                formal_inference.pack_views(batch * 2)

    def test_train_filter_and_partition(self):
        # The original encoder requires at least 200 validation records.
        rows = []
        audit = {}
        records = [("train", "fin", 0, "complete"), ("train", "fin", 1, "complete"),
                   ("train", "tat", 1, "complete"), ("train", "fin", 1, "source_missing"),
                   ("train", "fin", 0, "source_missing"), ("train", "fin", 1, "unknown")]
        records += [("validation", "fin", i % 2, "complete") for i in range(200)]
        for i, (side, source, label, status) in enumerate(records):
            uid = str(i)
            x = example(uid, side + source)
            audit[uid] = dict(id=uid, question_id=x.pop("question_id"),
                              company_group_id=x.pop("company_group_id"), source=source,
                              split=side, y=label, operand_status=status, operand_row_ids=["t3"],
                              operands=[dict(row_id="t3", column_index=1)])
            rows.append(json.dumps(x))
        archive = BytesIO()
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("input.jsonl", "\n".join(rows))
        with patch.object(formal_data, "Encoder", SyntheticEncoder), patch.object(formal_data, "model_ok"):
            matrices, idx, summary = formal_data.encode_training(archive, audit)
            self.assertEqual(matrices["train"].shape, (4, 512))
            self.assertEqual(matrices["validation"].shape, (200, 512))
            self.assertEqual(matrices["target"].tolist(), [0, 1, 0, 1])
            self.assertEqual(Counter(r["source"] for r in idx["train"]), {"fin": 4})
            self.assertEqual(summary["excluded_count"], 1)
            self.assertEqual(summary["omitted_tat_train"], 1)
            audit["0"]["company_group_id"] = audit["6"]["company_group_id"]
            with self.assertRaisesRegex(ValueError, "company overlap"):
                formal_data.encode_training(archive, audit)

    def test_cpu_deduplication_and_probabilities(self):
        batches = []

        def model(input_ids, attention_mask):
            self.assertEqual(input_ids.shape[1], 512)
            self.assertFalse(torch.is_grad_enabled())
            self.assertTrue(torch.equal(attention_mask, input_ids.ne(0).long()))
            batches.append(len(input_ids))
            x = input_ids[:, 1].float()
            return SimpleNamespace(logits=torch.stack([torch.zeros_like(x), x], dim=1))

        inputs = {"x": [1, 3, 2], "y": [1, 4, 2], "z": [1, 3, 2]}
        p = formal_inference.infer(model, inputs, batch=1)
        self.assertEqual(batches, [1, 1])
        self.assertEqual(p["x"], p["z"])
        self.assertGreater(p["y"], p["x"])
        self.assertAlmostEqual(p["x"], float(torch.sigmoid(torch.tensor(3.0))))
        self.assertTrue(np.isfinite(list(p.values())).all())
        with self.assertRaises(ValueError):
            formal_inference.infer(model, {"x": [2, 1]})
        with self.assertRaises(ValueError):
            formal_inference.infer(model, {}, batch=0)
