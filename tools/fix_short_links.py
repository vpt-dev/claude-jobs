#!/usr/bin/env python3
"""One-off repair of data/links.json after short links were found to be case-sensitive (Dec 2026).

  python3 tools/fix_short_links.py raw_dir data_dir

links.json used to be keyed by the lower-cased short link, so go.vansh.nyc/1zx and go.vansh.nyc/1zX shared one
destination and roles pointed at another employer's posting. This looks each stored key up in the source lists
(raw_dir, as downloaded by pipeline/fetch.sh):

  one link in the lists matches   the record is kept, now keyed by that link with its case
  several match                   dropped: it cannot be told which link was traced (the daily refresh traces them again)
  none match (listing gone)       dropped when its code has letters, kept otherwise

The file is then marked "_v": 2. Without that mark the build ignores short links with letters (pipeline/build.py),
so data that was never repaired cannot send a role to the wrong employer either.
"""
import collections
import glob
import json
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import identity as ID  # noqa: E402

LINK = re.compile(r"https?://[^\s\"'<>)\\|\]]+", re.I)


def repair(links, texts):
    """(repaired links, counts). texts are the contents of the source lists."""
    seen = collections.defaultdict(set)
    for t in texts:
        for u in LINK.findall(t):
            if ID.is_short(u):
                k = ID.nurl(u.replace("&amp;", "&"))
                seen[k.lower()].add(k)
    out, n = {}, collections.Counter()
    for k, v in links.items():
        if k == "_v":
            continue
        if links.get("_v") == 2 or not ID.is_short(k):
            out[k] = v
            n["kept"] += 1
            continue
        exact = seen.get(k.lower(), set())
        if len(exact) == 1:
            out[next(iter(exact))] = v
            n["kept"] += 1
        elif len(exact) > 1:
            n["ambiguous"] += 1
        elif ID.stale_short_key(k):
            n["gone"] += 1
        else:
            out[k] = v
            n["kept"] += 1
    out["_v"] = 2
    return out, n


def main():
    raw, data = sys.argv[1:3]
    path = os.path.join(data, "links.json")
    links = json.load(open(path))
    texts = []
    for f in sorted(glob.glob(os.path.join(raw, "*"))):
        if os.path.isfile(f):
            texts.append(open(f, encoding="utf-8", errors="replace").read())
    out, n = repair(links, texts)
    json.dump(out, open(path, "w"), indent=0, sort_keys=True)
    print(f"links kept {n['kept']} | dropped as ambiguous {n['ambiguous']} | dropped, listing gone {n['gone']}")


if __name__ == "__main__":
    main()
