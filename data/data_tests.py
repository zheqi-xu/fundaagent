"""No network, real annotations or original split files."""
import base64
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import download
import prepare
import splits


class DataPreparation(unittest.TestCase):
    def test_external_cache_only(self):
        with self.assertRaises(ValueError):
            download.external(download.HERE / "unused")
        with self.assertRaises(ValueError):
            download.external(download.HERE.parent)
        self.assertEqual(download.external(download.HERE.parent.parent), download.HERE.parent.parent)

    def test_pins_and_inventory(self):
        self.assertEqual(set(download.DATASETS), {"fb", "fin", "tat"})
        for spec in download.DATASETS.values():
            self.assertRegex(spec["tree"], "^[0-9a-f]{40}$")
            for dst, obj in spec["files"].items():
                self.assertNotIn("private", dst)
                self.assertEqual(Path(dst).name, dst)
                self.assertRegex(obj["sha256"], "^[0-9a-f]{64}$")
        with self.assertRaises(ValueError):
            download.checked_tree(b'{"sha": "a", "truncated": true}', {"tree": "a"})
        with self.assertRaises(ValueError):
            download.check_file(b"sample", {"sha256": "0" * 64}, "sample")

    def test_mocked_download(self):
        b = b"[]"
        git_id = hashlib.sha1(b"blob 2\0" + b, usedforsecurity=False).hexdigest()
        key = "test"
        spec = dict(repository="example/fixture", tree="1" * 40, branch="main",
                    files={"xyz.json": dict(path="data/x", sha256=splits.sha(b))})
        tree = dict(sha=spec["tree"], truncated=False, tree=[
            dict(type="blob", path="data/x", sha=git_id, size=2)])
        response = dict(content=base64.b64encode(b).decode(), encoding="base64")
        with patch.dict(download.DATASETS, {key: spec}), tempfile.TemporaryDirectory() as folder:
            with patch.object(download, "get", side_effect=[json.dumps(tree), json.dumps(response)]):
                download.download_one(key, Path(folder))
            self.assertEqual(prepare.load(Path(folder), key, "xyz.json"), [])

    def test_issuer_draw(self):
        def row(company, i, number):
            name = f"{company}/2000/page_{i}.pdf"
            return dict(id=name + "-1", filename=name, qa={"exe_ans": number})
        rows = [row(c, i, num) for c in "ABC" for i, num in enumerate([1, 2, 3, True, "3", float("inf")])]
        pool, first, rest = prepare.numeric_cohort(rows, 5)
        self.assertEqual((len(pool), len(first), len(rest)), (9, 5, 4))
        self.assertEqual({i[0] for i in first}, {"A", "B", "C"})
        self.assertFalse(set(first) & set(rest))
        self.assertEqual((pool, first, rest), prepare.numeric_cohort(list(reversed(rows)), 5))
        with self.assertRaises(ValueError):
            prepare.numeric_cohort(rows + rows[:1], 5)

    def test_grouping(self):
        groups = {i: [None, None] for i in "ABCDE"}
        dev = splits.grouped(groups, {"E"})
        self.assertTrue("E" in dev and set(groups) - dev)
        self.assertEqual(dev, splits.grouped(dict(reversed(list(groups.items()))), {"E"}))

    def test_tat_candidate(self):
        table = [["", "2024", "2023"], ["in millions", "", ""], ["sales", "90", "70"]]
        q = dict(uid="synthetic", question="What were sales in 2024?", answer_type="span",
                 answer_from="table", rel_paragraphs=[], req_comparison=False,
                 answer=["90"], scale="million", derivation="")
        context = dict(table=dict(uid="u", table=table), paragraphs=[],
                       questions=[q, dict(q, uid="text", answer_from="text")])
        info = prepare.tat_candidates([context])
        self.assertEqual(info["ids"]["candidate_before_issuer_exclusions"], ["synthetic"])
        self.assertEqual(info["excluded"]["not_table_only"], 1)
        with self.assertRaises(ValueError):
            prepare.tat_candidates([context, context])


if __name__ == "__main__":
    unittest.main()
