"""修订 16。纯离线核账，不读取实际批次、凭据或评测文件，无联网与提交入口。

下载端保留全部原始文件，向这里传入创建回执、终态、已登记的输入及下载指纹。
时间字段采用 UTC Unix 秒。只有 reserve_once 在指定目录独占写一份补发锁。
"""
from dataclasses import dataclass
from decimal import Decimal
import hashlib
import json
import math
from pathlib import Path

END = {'completed', 'cancelled', 'expired', 'failed'}
SKIPPED = {'batch_expired', 'batch_cancelled', 'batch_canceled'}
STATES = {'SUPPORTED', 'CONTRADICTED', 'INSUFFICIENT'}


def check(condition, reason):
    if not condition:
        raise ValueError(reason)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


@dataclass(frozen=True)
class Receipt:
    batch_id: str
    downloaded_at: float
    raw: bytes
    sha256: str


@dataclass(frozen=True)
class Batch:
    created: dict
    final: dict
    payload: bytes
    sha256: str
    files: dict  # file_id -> Receipt，含所有已声明的输出、错误文件
    cancel_requested_at: float | None = None
    retry: bool = False


def counts(job):
    a = job['request_counts']
    n, ok, bad = (a[k] for k in ('total', 'completed', 'failed'))
    check(all(type(x) is int and x >= 0 for x in (n, ok, bad)) and ok + bad <= n,
          'invalid request counts')
    return n, ok, bad


def next_step(job, *, timed_out=False, cancel_requested=False):
    """仅提示人工下一步。已收尾、正在取消或已终结时不重复取消。"""
    status = job['status']
    if status in END:
        return 'download_and_reconcile'
    if cancel_requested or status in {'cancelling', 'finalizing'}:
        return 'wait'
    check(status in {'validating', 'in_progress'}, 'unknown batch status')
    n, ok, bad = counts(job)
    if (timed_out or bad) and (ok + bad < n or n == 0):
        return 'cancel_then_wait'
    return 'wait'


def inspect(batch):
    """对账与识别未执行编号。计数、文件或返回归属有歧义时，拒绝形成补发清单。"""
    j, ref = batch.final, batch.created
    job, state, start = ref['id'], j['status'], ref['created_at']
    check(job and job == j['id'] and ref['input_file_id'] and ref['input_file_id'] == j['input_file_id']
          and start == j['created_at'], 'different job or input file')
    check(state in END, 'wait for terminal status')
    asked = batch.cancel_requested_at
    if asked is not None:
        check(math.isfinite(asked) and asked >= start, 'invalid cancellation request')
    if state == 'cancelled':
        check(asked is not None and j.get('cancelled_at') and j['cancelled_at'] >= asked,
              'no confirmed cancellation')
    check(digest(batch.payload) == batch.sha256, 'different input bytes')
    lines = {}
    for line in batch.payload.splitlines(keepends=True):
        k = json.loads(line)['custom_id']
        check(isinstance(k, str) and k.strip() and k not in lines, 'duplicate or empty input ID')
        lines[k] = line
    n, ok, bad = counts(j)
    check(n == len(lines) > 0, 'mismatched input count')
    named = [j[k] for k in ('output_file_id', 'error_file_id') if j.get(k)]
    check(len(set(named)) == len(named) and set(named) == set(batch.files), 'unverified file inventory')
    returned, skipped, audit = {}, set(), {}
    for fid in named:
        f = batch.files[fid]
        check(f.batch_id == job and math.isfinite(f.downloaded_at) and start <= f.downloaded_at
              and digest(f.raw) == f.sha256, 'wrong batch, download time or digest')
        audit[fid] = dict(sha256=f.sha256, downloaded_at=f.downloaded_at)
        for line in f.raw.splitlines():
            row = json.loads(line)
            k = row['custom_id']
            check(k in lines and k not in returned and k not in skipped, 'unknown or duplicate receipt')
            resp, err = row.get('response'), row.get('error')
            check(isinstance(resp, dict) and type(resp.get('status_code')) is int or
                  resp is None and isinstance(err, dict) and err.get('code'), 'ambiguous result')
            if resp is None and err['code'] in SKIPPED:
                check(not err.get('usage') and not row.get('usage'), 'skip marker carries usage')
                skipped.add(k)
            else:
                returned[k] = dict(batch_id=job, file_id=fid, downloaded_at=f.downloaded_at, row=row)
    passed = sum((x['row'].get('response') or {}).get('status_code') == 200 for x in returned.values())
    errors = len(returned) - passed
    # 未执行标记在不同回执中可单列，或整体计入 failed。不得吞掉未归属的失败数。
    check(ok == passed and bad in {errors, errors + len(skipped)}, 'unaccounted completion or error')
    missing = [k for k in lines if k not in returned]
    check(not missing or state in {'expired', 'cancelled'}, 'unexpected missing IDs')
    log = dict(batch_id=job, input_file_id=ref['input_file_id'], status=state, created_at=start,
               payload_sha256=batch.sha256, files=audit, counts=j['request_counts'],
               cancel_requested_at=asked, cancelled_at=j.get('cancelled_at'), expired_at=j.get('expired_at'),
               missing_ids=missing, missing_count=len(missing), markers=sorted(skipped))
    return lines, returned, log


def plan(originals):
    """保留原始行顺序、空白、换行及 custom_id。只输出本次应核对的字节和本地审计清单。"""
    logs, ids, lines = {}, set(), []
    for b in originals:
        check(not b.retry, 'never retry a retry')
        index, _, audit = inspect(b)
        check(audit['batch_id'] not in logs and ids.isdisjoint(index), 'overlapping original batches')
        logs[audit['batch_id']] = audit
        ids.update(index)
        lines.extend(index[k] for k in audit['missing_ids'])
    payload = b''.join(lines)
    check(logs and payload.splitlines(keepends=True) == lines, 'unsafe line concatenation')
    return payload, dict(originals=logs, count=len(lines), sha256=digest(payload))


def reserve_once(directory, originals, *, confirmed_sha256, budget, at):
    """仅供人工核对后调用。使用本次运行固定的私有目录。锁存在或创建回执不明时禁止重开。"""
    payload, log = plan(originals)
    check(payload and confirmed_sha256 == log['sha256'] == budget['retry_payload_sha256'],
          'no missing IDs or changed retry bytes')
    paid, held, incremental, total, projected = (Decimal(str(budget[k])) for k in
          ('actual_usd', 'reserve_usd', 'increment_reserve_usd', 'total_usd', 'projected_usd'))
    check(paid >= 0 and held >= incremental > 0 and abs(paid + held - total) < Decimal('1e-15')
          and total <= projected <= 65, 'budget stop')
    check(math.isfinite(at) and all(at >= t for j in log['originals'].values()
          for t in [j['created_at'], j['cancelled_at'] or 0, j['expired_at'] or 0,
                    *(f['downloaded_at'] for f in j['files'].values())]), 'premature reservation')
    log.update(reserved_at=at, budget=budget)
    raw = json.dumps(log, sort_keys=True, default=str, allow_nan=False).encode()
    with (Path(directory) / 'r16_retry_once.json').open('xb') as out:
        out.write(raw)
    return payload, log


def finalize(originals, parse, *, retry=None, lock=None, late=()):
    """parse(custom_id, raw_row) 返回 decision 和 failure。无效或缺失结果绝不映射为无法核验。

    late 仅接收原批后来补齐的已核验来源快照。重复留存，按下载时间选择先到的实际回执。
    所有批次和原始字节仍须由下载端完整留存并计费，包括重复返回。
    """
    originals = list(originals)
    payload, audit = plan(originals)
    check(bool(payload) == (retry is not None) == (lock is not None), 'unsettled or unplanned retry')
    batches = list(originals)
    if retry is not None:
        check(retry.retry and retry.payload == payload and retry.created['id'] not in audit['originals']
              and all(lock[k] == v for k, v in audit.items()) and retry.created['created_at'] >= lock['reserved_at'],
              'unbound retry')
        batches.append(retry)
        audit['reserved_at'] = lock['reserved_at']
    all_ids = set()
    logs, executions = [], []
    for b in batches + list(late):
        index, rows, log = inspect(b)
        if len(logs) >= len(batches):
            original = audit['originals'].get(log['batch_id'])
            check(original and not b.retry and all(original[k] == log[k] for k in
                  ('input_file_id', 'created_at', 'payload_sha256')), 'unrelated late return')
            if retry:
                check(all(x['downloaded_at'] >= retry.created['created_at'] for k, x in rows.items()
                          if k in original['missing_ids']), 'returned before retry')
        if not b.retry:
            all_ids.update(index)
        logs.append(log)
        executions.extend(rows.items())
    winners, duplicates, failures, decisions = {}, [], {}, {}
    seen, redownloads = {}, []
    for k, x in sorted(executions, key=lambda pair: pair[1]['downloaded_at']):
        # 后续原批快照可能重复包含已下载的行。相同批次、相同编号的同一行只计一次。
        identity = (x['batch_id'], k)
        if identity in seen:
            check(x['row'] == seen[identity]['row'], 'conflicting rows in one batch')
            redownloads.append(x)
            continue
        seen[identity] = x
        if k in winners:
            check(winners[k]['downloaded_at'] < x['downloaded_at'], 'ambiguous first download')
            duplicates.append(x)
        else:
            winners[k] = x
    for k in sorted(all_ids):
        if k not in winners:
            failures[k] = 'missing_after_retry'
            continue
        row = winners[k]['row']
        if row.get('error') or (row.get('response') or {}).get('status_code') != 200:
            failures[k] = 'http_or_provider_error'
            continue
        parsed = parse(k, row)
        if parsed.get('failure') or parsed.get('decision') not in STATES:
            failures[k] = parsed.get('failure') or 'invalid_decision'
        else:
            decisions[k] = parsed['decision']
    check(len(failures) + len(decisions) == len(all_ids), 'unresolved denominator')
    audit.update(jobs=logs, retry_id=retry.created['id'] if retry else None, planned=len(all_ids),
                 technical_failures=failures, duplicate_count=len(duplicates), valid=len(decisions),
                 redownload_count=len(redownloads),
                 selected={k:{f:row[f] for f in ('batch_id','file_id','downloaded_at')}
                           for k,row in winners.items()})
    return dict(audit=audit, winners=winners, duplicates=duplicates,
                redownloads=redownloads, decisions=decisions)
