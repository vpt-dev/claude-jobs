import json, os
d = json.load(open(os.environ["RUNNER_TEMP"] + "/out/state.json"))
for n in ("workable", "roberthalf", "randstad", "insidehighered", "highered", "nearby", "realwork"):
    for j in d["sources"].get(n, {}).values():
        print("KEPT", n, "|", j["title"], "|", j["company"], "|", j["places"], j["group"], j["pay"], j["posted"], j["note"], j["url"][:90])
for k, b in d["boards"].items():
    if k[:4] in ("isol", "hire"):
        for j in b.get("jobs", []):
            print("BOARD", k, j["title"], j["company"], j["places"])
