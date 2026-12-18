# Source scout (scout.py): link counting and known/new marking. Run through tests/run.py.
import sys as _sys
_sys.path.insert(0, ROOT)
import scout as _scout  # noqa: E402

_known = "simplifyjobs/summer2027-internships\nnewboard-old.io\n"
_posts = [
    {"title": "Where do you find internships?", "url": "u1",
     "text": "I use https://github.com/foo/bar-list and https://www.newboard.io/jobs?x=1, also Simplify and LinkedIn. "
             "https://reddit.com/r/x https://imgur.com/a.png https://newboard-old.io"},
    {"title": "x", "url": "u2", "text": "https://newboard.io and https://github.com/SimplifyJobs/Summer2027-Internships.git",
     "comment_text": "handshake is better"},
]
_sites, _repos, _named = _scout.mentions(_posts, _known)
_s = {x["site"]: x for x in _sites}
check(_s.get("newboard.io", {}).get("posts") == 2 and not _s["newboard.io"]["known"], "scout: new site counted once per post", str(_sites))
check(_s.get("newboard-old.io", {}).get("known") is True, "scout: known site marked known", str(_sites))
check("reddit.com" not in _s and "imgur.com" not in _s, "scout: generic sites ignored", str(_sites))
_r = {x["repo"]: x for x in _repos}
check(_r.get("SimplifyJobs/Summer2027-Internships", {}).get("known") is True, "scout: known repo (.git stripped)", str(_repos))
check(_r.get("foo/bar-list", {}).get("known") is False, "scout: new repo", str(_repos))
check(_named.get("simplify") == 1 and _named.get("handshake") == 1, "scout: named sources counted", str(_named))
check(bool(_scout.LIST_LIKE.search("Summer 2027 tech internships, updated daily")) and
      not _scout.LIST_LIKE.search("AI agent that tailors your resume"), "scout: list-like repos")
print("scout checks done")
