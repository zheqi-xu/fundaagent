"""修订 13，X 的公开输入与确定性文本解析。

只在制作共同输入时读取真实出处。核验端只接收该输入经过 JSON 往返后的
内容，不查询题库、引用 ID、模板样本或网络。保留原始证据标题；解析的是
这些标题和引文，不表示能从任意财报 PDF、自由问题或段落独立提取事实。
"""
import re


_TOP = {"question", "claim", "assertion", "evidence", "citations"}
_DATE = r"[0-9]{4}-[0-9]{2}-[0-9]{2}"
_AMOUNT = r"[+-]?[0-9]+(?:\.[0-9]+)?"
_QUESTION = re.compile(
    r"What was (?P<company>\S+)'s (?P<scope>consolidated|entity-wide|parent-only) "
    r"(?P<label>[^|\n]+?) in (?P<q>Q[1-4]) of FY(?P<year>[0-9]{4}) alone, "
    r"based on the cited cumulative reports\?"
)
_TITLE = re.compile(
    r"(?P<company>\S+) \| (?P<form>10-K|10-Q|Q1|H1|M9|FY) FY(?P<fy>[0-9]{4}) \| "
    rf"(?P<duration>FY|9M|H1|Q1) (?P<start>{_DATE}) to (?P<end>{_DATE}) \| "
    r"(?P<scope>entity-wide|consolidated|parent-only) \| (?P<label>[^\n|]+?) "
    rf"(?P<unit>USD|CNY) (?P<value>{_AMOUNT}) \| (?P<document>\S+) (?P<locator>\S+)"
)
_SEC = re.compile(
    rf"SEC filing, CIK (?P<cik>[0-9]{{1,10}}), filed (?P<filed>{_DATE}): "
    r"(?P<filing_url>\S+)\nCompany Facts: (?P<url>\S+)"
)
_CN_LINES = re.compile(r"p[0-9]+:L([0-9]+)-([0-9]+)")
_CN_HEADER = re.compile(r"p[0-9]+:L[0-9]+")
_SHA = re.compile(r"Source SHA-256: ([a-f0-9]{64})")
_METRICS = {
    "CN": {
        "revenue": "revenue",
        "net income attributable to the parent": "net_income_attributable_to_parent",
        "net cash from operating activities": "operating_cash_flow",
    },
    "US": {
        "net income (loss)": "NetIncomeLoss",
        "net cash from operating activities": "NetCashProvidedByUsedInOperatingActivities",
        "contract revenue excluding assessed tax": "RevenueFromContractWithCustomerExcludingAssessedTax",
        "revenue": "Revenues",
        "net profit margin": "net_profit_margin",
    },
}


def render_x(v):
    """原题面、原句、原摘录各出现一次，附必要的文献出处，各方法共用。"""
    evidence = []
    for entry in v["evidence"]:
        key = entry["id"]
        source = v["facts"][key]
        text = entry["text"]
        if "cik" in source:
            text += (f"\nSEC filing, CIK {source['cik']}, filed {source['filed']}: "
                     f"{source['filing_url']}\nCompany Facts: {source['url']}")
        text += f"\nSource SHA-256: {source['source_sha256']}"
        evidence.append({"id": key, "text": text})
    return dict(question=v["question"], claim=v["claim"],
                assertion={k: v["assertion"][k] for k in ("value", "unit")},
                evidence=evidence, citations=list(v["citations"]))


def _match(pattern, text):
    match = pattern.fullmatch(text)
    if not match:
        raise ValueError("unrecognised source format")
    return match


def _fact(text):
    body, _, checksum = text.rpartition("\n")
    title, _, rest = body.partition("\n")
    record = _match(_TITLE, title).groupdict()
    record["source_sha256"] = _match(_SHA, checksum)[1]
    record["fy"] = int(record["fy"])
    if record["form"].startswith("10-"):
        # 两个链接保留原值，不能用推导的“正确”链接替代被核验的出处。
        record.update(_match(_SEC, rest).groupdict())
        record.update(market="US", cik=int(record["cik"]))
    else:
        # 根据公开定位符中的行跨度从末尾切分，保留原表头和跨行文本。
        span = _match(_CN_LINES, record["locator"])
        count = int(span[2]) - int(span[1]) + 1
        lines = rest.split("\n")
        if not 0 < count < len(lines):
            raise ValueError("ambiguous row")
        locator, _, header = "\n".join(lines[:-count]).partition(" ")
        row = "\n".join(lines[-count:])
        _match(_CN_HEADER, locator)
        if not header.strip() or not row.strip():
            raise ValueError("empty excerpt")
        record.update(market="CN", url=record["document"], header_locator=locator,
                      header=header, row=row)
    record["metric"] = _METRICS[record["market"]][record.pop("label")]
    return record


def _string(s):
    return isinstance(s, str) and bool(s.strip())


def parse_x(v):
    """只解析最小公开输入。不能唯一解析时返回 None，调用方须记为无法核验。"""
    try:
        if not isinstance(v, dict) or set(v) != _TOP or not _string(v["claim"]):
            return None
        a, evidence, refs = v["assertion"], v["evidence"], v["citations"]
        if not isinstance(a, dict) or set(a) != {"value", "unit"}:
            return None
        if not re.fullmatch(_AMOUNT, a["value"]) or not _string(a["unit"]):
            return None
        if not isinstance(refs, list) or not all(map(_string, refs)) or not isinstance(evidence, list):
            return None
        q = _match(_QUESTION, v["question"])
        # 仅由题面识别目标。不能从可能被替换的证据行反推目标公司、口径或期间。
        market = "US" if q["scope"] == "entity-wide" else "CN"
        assertion = dict(a, company=q["company"], scope=q["scope"],
                         metric=_METRICS[market][q["label"]], period=f"FY{q['year']} {q['q']}")
        facts = {}
        for entry in evidence:
            if not isinstance(entry, dict) or set(entry) != {"id", "text"}:
                return None
            key = entry["id"]
            if not _string(key) or key in facts or not _string(entry["text"]):
                return None
            facts[key] = _fact(entry["text"])
        # 缺一份证据是可解析的场景，应交由原审核规则处理，不能替其做决定。
        return dict(v, assertion=assertion, facts=facts)
    except (TypeError, KeyError, ValueError):
        return None


def review_x(v):
    """核验入口只接受 render_x 生成的公开视图，禁止回退旧字段。"""
    import r3_graph

    parsed = parse_x(v)
    if parsed is None:
        return {m: dict(decision="unverified", reason="unparseable_input")
                for m in ("M5-adapted", "M6")}
    adapted = r3_graph.adapted_x(parsed)
    return {"M5-adapted": adapted, "M6": r3_graph.graph(parsed, adapted)}
