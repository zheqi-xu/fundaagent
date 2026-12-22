"""Canonical serialization used in the frozen benchmark. No filesystem initialization."""
import hashlib, json

SEED = 2417

def sha(b): return hashlib.sha256(b).hexdigest()


def blob(obj): return (json.dumps(obj,ensure_ascii=False, sort_keys=True,separators=(',',':'))+'\n').encode()
