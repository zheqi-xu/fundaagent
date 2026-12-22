"""Download explicitly requested public annotations to a new external directory."""

import argparse
import base64
import hashlib
import json
from pathlib import Path
import subprocess
from urllib.parse import quote


HERE = Path(__file__).resolve().parent
MANIFEST = json.loads((HERE / "sources.json").read_bytes())
DATASETS = MANIFEST["datasets"]


def external(path):
    location = Path(path).expanduser().resolve()
    if location.is_relative_to(HERE.parent):
        raise ValueError("Data must remain outside the checkout")
    return location


def check_file(data, spec, name):
    if hashlib.sha256(data).hexdigest() != spec["sha256"]:
        raise ValueError(f"{name}: SHA-256 mismatch with the recorded data source")
    return data


def checked_tree(data, spec):
    tree = json.loads(data)
    if tree["sha"] != spec["tree"] or tree.get("truncated", True):
        raise ValueError("Unexpected Git tree or incomplete inventory")
    return {x["path"]: x for x in tree["tree"] if x["type"] == "blob"}


def get(url):
    # curl -q skips the user's .curlrc. Never supply a credential or use HTTP.
    return subprocess.run(
        ["curl", "-q", "-fsSL", "--connect-timeout", "16", "--max-time", "130",
         "--proto", "=https", "--proto-redir", "=https", url],
        stdout=subprocess.PIPE, check=True,
    ).stdout


def download_one(key, output):
    spec = DATASETS[key]
    repo = spec["repository"]
    api = "https://api.github.com/repos/" + repo
    tree_data = get(f"{api}/git/trees/{spec['tree']}?recursive=1")
    entries = checked_tree(tree_data, spec)
    if key == "fb":
        (output / "fb_tree.json").write_bytes(tree_data)
    for name, file in spec["files"].items():
        entry = entries[file["path"]]
        try:
            response = json.loads(get(f"{api}/git/blobs/{entry['sha']}"))
            if response["encoding"] != "base64":
                raise ValueError("Unsupported Git blob representation")
            data = base64.b64decode(response["content"])
        except subprocess.CalledProcessError:
            # A branch copy can be accepted only if both recorded digests match.
            data = get(f"https://raw.githubusercontent.com/{repo}/{spec['branch']}/{quote(file['path'])}")
        if len(data) != entry["size"]:
            raise ValueError("Wrong Git blob size")
        obj = b"blob " + str(len(data)).encode() + b"\0" + data
        if hashlib.sha1(obj, usedforsecurity=False).hexdigest() != entry["sha"]:
            raise ValueError("Wrong Git blob ID")
        (output / name).write_bytes(check_file(data, file, name))
        print(key, name, file["sha256"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=external)
    parser.add_argument("datasets", nargs="+", choices=sorted(DATASETS))
    args = parser.parse_args()
    args.destination.mkdir(parents=True, exist_ok=False)
    for key in dict.fromkeys(args.datasets):
        download_one(key, args.destination)


if __name__ == "__main__":
    main()
