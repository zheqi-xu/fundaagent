"""M5: unchanged F024 Review.audit, isolated and offline, plus a separate coverage code.

Only visible excerpts enter the historical reviewer. A source here is a supplied
excerpt ID and its full text, not an independently retrieved or verified PDF.
Use FUNDAAGENT_F024_DIR to point at the frozen research_flow directory.
Hashes are checked before executing the exact source bytes. No mutable imports
from earlier experiments, saved answers, generation, retrieval or model calls.
"""
import hashlib
import os
from pathlib import Path
import re
import sys
from threading import RLock
from types import ModuleType, SimpleNamespace

HASHES = {
    "__init__": "44f10d156e7f9414c0b2593c3b3a2813fc75762ac3449b02f744e0a83a52fa10",
    "common": "619195f97bd969f91d326af1ff48d93d51face07959a253bb859939d7bfeac5e",
    "financial_evidence": "e90a709c36ca85cc49c9218c9b2a5ca6ca3df37b44b166029f15178537ab302a",
    "rag_research": "f54204cb62f2fef9dc8c03c48901f80205c543df9de9fd6f725d17810560ee3c",
    "review": "2eb7e01c2c11139a5aaf2aff74388a40acf3fdb6bd8442302dd867779487c68a",
}
_LOADER_LOCK = RLock()
_RUNTIME = None
METRIC = {"revenue": "营业收入", "net_income_attributable_to_parent": "归母净利润",
          "operating_cash_flow": "经营活动产生的现金流量净额"}
SCOPE = {"consolidated": "group", "parent-only": "parent"}
UNIT = {"CNY": "元", "CNY yuan": "元", "percent": "%"}


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _excerpt(e, cache):
    # 不读取原 PDF 或相邻页。可见摘录是唯一来源，哈希只针对该摘录。
    if _sha(e["text"].encode()) != e["text_sha256"]:
        raise ValueError("excerpt hash mismatch")
    return e["text"], ""


def _load():
    global _RUNTIME
    with _LOADER_LOCK:
        if _RUNTIME is not None:
            return _RUNTIME
        root = Path(os.environ["FUNDAAGENT_F024_DIR"])
        sources = {k: (root / (k + ".py")).read_bytes() for k in HASHES}
        for k, body in sources.items():
            if _sha(body) != HASHES[k]:
                raise RuntimeError(f"F024 snapshot hash mismatch: {k}.py")
        # 只执行校验过的源码，不搜索旧项目中的模块或 .pyc，不写回快照。
        pkg = "_fundaagent_f024_" + str(id(sources))
        for k, body in sources.items():
            name = pkg if k == "__init__" else pkg + "." + k
            module = ModuleType(name)
            module.__file__ = str(root / (k + ".py"))
            module.__package__ = pkg
            sys.modules[name] = module
            if name == pkg:
                module.__path__ = []
            else:
                setattr(sys.modules[pkg], k, module)
            exec(compile(body, module.__file__, "exec"), module.__dict__)
        runtime = sys.modules[pkg]
        # 沿用 F025 的证据访问边界，在独立的内存副本中替换两条 I/O 路径。
        runtime.rag_research.page_text = _excerpt
        runtime.financial_evidence.document = lambda e, cache: []
        _RUNTIME = runtime
        return runtime


def _run_original(runtime, visible):
    a = visible["assertion"]
    refs = list(visible["citations"])
    by_id = {}
    packet = {"query": visible["question"], "evidence": []}
    for e in visible["evidence"]:
        ident, text = e["id"], e["text"]
        if ident in by_id:
            raise ValueError("duplicate visible evidence id")
        by_id[ident] = text
        digest = _sha(text.encode())
        packet["evidence"].append(dict(evidence_id=ident, text=text, text_sha256=digest,
            file_sha256=digest, source_document_path="excerpt:" + ident,
            locator={"pdf_physical_page": None}, document_type="公司公告摘录"))
    # 不补齐字段、不换算币种、不更改数值或截短引文。
    c = dict(claim_id="claim", kind="numeric", text=visible["claim"], rag_ids=refs,
             quotes=[by_id.get(i, "") for i in refs], wind_fact_ids=[],
             metric=METRIC.get(a["metric"], a["metric"]), value=a["value"],
             period=a["period"], scope=SCOPE.get(a["scope"], a["scope"]),
             unit=UNIT.get(a["unit"], a["unit"]))
    out = runtime.review.audit(
        dict(facts=[], quarantine=[], availability_limited=[]),
        dict(documents=[], numeric_conflicts=[]), dict(calculations=[]),
        dict(claims=[], private_research={"claims": [c]}, private_rag_evidence_packet=packet),
        spec=SimpleNamespace(as_of=None, company=a["company"], options={}))
    return c, out["private_research_review"]["claims"][0]


def review(visible: dict) -> dict:
    """Preserve the raw decision. Unsupported representations are unverified."""
    rt = _load()
    c, raw = _run_original(rt, visible)
    checks = {k: v["status"] for k, v in raw["field_checks"].items()}
    diag = dict(snapshot="F024", version=rt.VERSION, source_mode="excerpt_only",
                raw_status=raw["status"], raw_accepted=raw["accepted"], raw_checks=checks,
                raw_binding_statuses=[b["status"] for b in raw["binding_results"]])

    def result(decision, reason):
        return dict(decision=decision, reason=reason, diagnostics=diag)

    # 分开记录原始判定与可适用性。核验器只能查直接披露，不会执行差分推导。
    if visible.get("calculation", "direct") != "direct":
        return result("unverified", "derived_claim_not_supported")
    if not c["rag_ids"]:
        return result("unverified", "no_citation")
    if len(c["rag_ids"]) != 1:
        return result("unverified", "multiple_inputs")
    if c["unit"] not in rt.rag_research.FACTORS:
        return result("unverified", "unsupported_unit")
    if c["scope"] not in ("group", "parent", "UNKNOWN"):
        return result("unverified", "unsupported_scope")
    if not re.fullmatch(r"20\d\d(?:Q[1-4]|H1|YTD9|FY)", raw["claim"]["period"] or ""):
        return result("unverified", "unsupported_period")
    if checks["budget"] != "VERIFIED":
        return result("unverified", "over_native_budget")
    if checks.get("numeric_contract") or any(c[k] in ("", "UNKNOWN", None) for k in ("metric", "value")):
        return result("unverified", "unrepresentable_assertion")
    if raw["accepted"]:
        return result("accept", "native_verified")
    if checks.get("source:" + c["rag_ids"][0]) == "CONFIRMED_CONFLICT":
        return result("reject", "native_source_conflict")
    if "CONFIRMED_CONFLICT" in diag["raw_binding_statuses"]:
        return result("reject", "native_binding_conflict")
    # 引文缺少小数、英文表头或单元格解析失败时，不能把“未匹配”计作检错。
    return result("unverified", "no_verified_binding")
