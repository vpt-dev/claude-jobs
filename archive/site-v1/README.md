# Site v1 (full page), archived 18 Dec 2026

The page was stripped down on 18 Dec 2026 to a plain Board (listing, link, basic filters, your own status) and the
Tracker. Everything that was removed is kept here so it can be built back in later. Nothing in this folder is served
or run: Cloudflare Pages serves only `site/`.

| File | What it is |
| --- | --- |
| `template_full.html` | The whole five-tab page as it was on `main` at commit `ffd0e53` (the old `pipeline/template.html`). |
| `page_check_full.js` | The page test that went with it (the old `tests/page_check.js`). |
| `manifest_full.webmanifest` | The home-screen app manifest that opened on For you and had three shortcuts. |

The same commit is also kept whole on the branch `archive/site-v1-full`, which has the matching `site/`, pipeline and
tests. To see the old page running: check that branch out and open `site/index.html` through any static file server.

## What each removed piece did, and where it is in `template_full.html`

Line numbers are for `template_full.html`. Each piece is plain JavaScript over the same data the page still loads
(`window.JOBS` from `data.js`, columns in the `C` map; `window.ELIG` from `elig.js`), so most can be pasted back.

| Piece | Lines | What it did | Needs |
| --- | --- | --- | --- |
| Number tiles | 205, 1159-1163 | Open roles, internships, new grad, pay band, first listed this week. | Nothing. |
| Full filter rail | 207-262, 434-500 | Location, degree, visa, pay band, salary, employer kind, hide applied, new since last visit, three sorts. | `filtered()` and `DEF` state. |
| Saved searches | 265, 738-762 | Preset and named filter sets, synced through the sheet's `prefs.saved`. | `setPrefs`, still in the page. |
| Pay display | 502-515 | `payBox` (stated, estimated, yearly equivalent), pay-band tags `BARTAG`, degree tag `DEGL`, reference number, "also at" links. | Columns `pay, annual, est, bar, cur, deg, req, alts`, all still in `data.js`. |
| For you tab | 280-299, 927-1070 | Internships in scope judged against the profile: `fyJudge` (match, conditional, unknown, list-only, ruled out, with the reason and the posting's sentence), `fyLists`, place and field chips (`FY_LON`, `FY_GTA`, `fyPlaces`, `fyField`), company picks, application-system and login tag (`ATS_NAME`, `howTag`), "Not shown above" audit table. | `elig.js` (`ELIG`, `ELIG_INFO`, `PICKS`), still built by `pipeline/elig_build.py`. |
| Your own check with the employer | 959-962, 996 | Asked / confirmed / said no, kept in the tracker note; outranked the posting's reading. | `setApp`, still in the page (off while `READ_ONLY`). |
| Sites to check by hand | 291-296, 1071-1109 | List of careers sites that cannot be read automatically, with a "Checked" date kept on the device. | Nothing. |
| OA / technical tests tab | 301-312, 1112-1148 | Firms known for coding tests (`OA_KINDS` name lists by kind), one role per firm, soonest closing first. | `fyJudge`, `fyRow`. |
| Insights: data check | 356-360, 900-921 | What the last refresh read and which sources failed (`window.HEALTH`). | `HEALTH` in `data.js`, still written. |
| Insights: charts | 361-376, 854-899, 922-925 | Weekly new roles by country, month-by-firm heatmap of summer internship postings, median stated pay by firm. Hand-drawn SVG, no library. | The `#tip` tooltip element and its CSS. |
| Explainers | 379-392 | How For you decides, the pay band, how pay is handled. | Nothing. |

## Plugging a piece back in

1. Edit `pipeline/template.html`, never `site/index.html` alone: every refresh copies the template over it.
2. Copy the markup (the `<section>` or the controls), the CSS rules it uses (lines 19-186 of the archived file) and the
   script block listed above. For a whole tab, also add its link to `<nav class="tabs">` and its name to `VS` in `route()`.
3. Copy `pipeline/template.html` to `site/index.html` in the same change.
4. Put the matching checks back in `tests/page_check.js` (see `page_check_full.js`). That test gates the daily refresh,
   so a page change without its test change can stop the site from publishing.
5. Run `node tests/page_check.js site` and `python3 tests/run.py`.
