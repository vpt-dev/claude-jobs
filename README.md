# claude-jobs

Internships and new-grad roles in tech, data and quant across the US, UK and Canada, published as a static site at
https://claude-jobs.pages.dev (Cloudflare Pages serves the `site/` folder on every push to `main`).

## What runs

`bash refresh.sh auto` does everything and publishes. It is run daily by a scheduled job on the owner's Mac, and by
`.github/workflows/crawl.yml` when GitHub Actions is available. `quick` skips the hour-long read of employer boards;
`auto` does that read when the last one is over six days old or was made by an older version of the crawler.

1. `tests/run.py` — the regression suite. A failing suite stops the run before anything is touched.
2. `pipeline/fetch.sh` — downloads the public lists. A failed or cut-short download keeps the previous copy and is reported.
3. `crawl.py` — reads employer boards (Greenhouse, Lever, Ashby, SmartRecruiters, Workable, Workday) listed in `seeds.json`.
   Boards that fail keep their previous roles for up to 14 days. `reed.py` adds UK roles when a Reed key is present.
4. `pipeline/build.py` — one row per vacancy (see below), written to the work folder with a health summary.
5. `probe.py` — looks for the employer boards behind roles known only from lists.
6. `pipeline/targets.py` and `check_postings.py` — read postings that have no stored evidence, or whose evidence is over
   about ten days old. Sites that rule out automated reading (`identity.NO_READ`) are never opened.
7. `pipeline/elig_build.py` — judges every UK, Canada and unplaced internship, and every US software internship (in the US
   only software roles are wanted), against `profile.json`. It also picks one role per company and writes the apply feed
   (see below).
8. `pipeline/assemble.py` and `tests/page_check.js` — write `site/` and run the page's own script against it. A dataset
   that shrank sharply, or a page that fails its checks, is not published.
9. `tests/release_check.py` — before publishing, `data.js`, `elig.js` and `apply_feed.json` must agree role by role
   (every role in scope judged and nothing else, twelve fields each, one build date, the same picks, no held link
   picked). After publishing, the deployed files must be this build's files and the feed must be JSON; if not, the
   refresh ends with an error so the scheduled run on GitHub reports it.

## Apply feed

`site/apply_feed.json` (https://claude-jobs.pages.dev/apply_feed.json) is what the auto-apply runs read instead of the page:
one record per open role in For you scope, with its eligibility state and reason, closing date, the application system
behind the link (`ats`), whether it needs a login (`login`: none, google, account, unknown) and `pick`, the one role to
apply to at that company (Software Engineer first, then the closest; no quant; in the US software engineering only). The
queue is a filter: `pick` true, `login` none or google, sorted by closing date. `hold` says why a role's link must not be
applied through: the same link is listed under another employer, or it ends on an error page. A held role is never a pick. Logic in `pipeline/apply.py`; sign-in seen
on particular sites (mostly Workday tenants with Google sign-in or guest apply) goes in `data/login.json`.

Postings that the employer's system reports as gone (not found on Greenhouse, Lever, Ashby, SmartRecruiters or Workday, or a
page that says the job is closed) are kept in `evidence.json` under `closed`, shown as Closed on the site and left out of
the feed. Links only a list carries, on sites this site may not open, sit in their own For you group.

## Career-site watcher

`watch.py` reads the career sites whose job alerts are switched off (`data/watch/boards.json`, mostly Workday) every
30 minutes from `.github/workflows/watch.yml`, and from a Mac via `tools/watch_mac.sh` (install with
`tools/install_watch_mac.sh`). GitHub starts this repository's scheduled runs only about twice a day, so one run of
`watch.yml` makes a pass every 30 minutes for about 5.5 hours and then starts the next run itself; the schedule only
restarts that chain if it breaks (repository variable `WATCH_LOOP=off` turns the chain off). Roles seen for the first time go to `new.json` on the `watch-data` branch (kept off
`main` so it does not rebuild the site); `alerts/lists.py` reads that as list `ats-watch` and queues what passes the
rules. Workday answers GitHub's runners with 429 after a few boards, so each pass reads the boards tried longest ago
first and leaves the rest for the next pass; a site that keeps answering 429 goes to the back of the queue and no
longer stops the pass, and a board read before is only paged until a page holds nothing new.

`roles.json` on the same branch holds every wanted role open now on the boards read, whether or not it was new to the
watcher, and the site build shows them (`pipeline/build.py`). The Mac writes its own copies (`new_workday.json`,
`roles_workday.json`, `seen_workday.json`, `status_workday.json`) so that the two never overwrite each other's finds;
GitHub's runner folds the Mac's finds into `new.json`. Once a week each Workday site is searched in full, which is how
a role that has closed is noticed and dropped.

## On-time runs and the health check

GitHub starts scheduled runs only four to six times a day here, so the career-site watcher, which is always running,
starts the overdue ones between its passes (`tools/tick.py`, with the minutes between runs for each). `health.yml` runs
`tools/health.py` every two hours: it checks that every feed is still arriving and keeps one GitHub issue, "Job system
health", open while something is wrong. GitHub emails the owner when it opens or a new problem joins it. The same result
is `health.json` on the `health-data` branch.

**For the next season change one line:** `target` in `profile.json`. `season.py` reads it, and every term rule, title
filter and search reads that. The health check asks for it from July.

## The iPhone app

The site installs as an app: open https://claude-jobs.pages.dev in Safari, press Share, then **Add to Home Screen**.
Opened from the home screen it runs full screen with a bottom tab bar and pull to refresh (`site/app.js`, `site/app.css`),
keeps the last copy for use with no signal (`site/sw.js`), and can show **phone alerts** for new ★ company picks and
application updates. Alerts are Web Push sent by `apps_script/Push.gs` in the Claude Jobs sheet every 15 minutes: no Apple
developer account, no server and no GitHub secrets. The signing key is made on the phone and kept in the script's
properties; `tests/test_push.js` checks the encryption and signing against Node's crypto.

The home-screen app keeps its own storage, separate from Safari, so connect the sheet once inside the app
(Tracker > Sync between your devices), then Tracker > Phone alerts > Turn on alerts. The sheet needs `Push.gs` added
next to `Code.gs` and the web app redeployed as a new version (Deploy > Manage deployments > edit > New version).

## The rules the code keeps

- **One vacancy, one row.** `identity.py` keys a vacancy by its requisition on the employer's system. The same title in
  two cities stays two rows with two links. A list entry that links through the list's own site joins an employer row
  only when employer, title, type and town agree.
- **Unknown stays unknown.** `places.py` returns `??` for a location it cannot place; such roles are kept and labelled.
  A posting that was not read is "unknown", never a match and never a mismatch.
- **Four states, with evidence.** `eligibility.py` extracts whole requirement sentences and returns match, conditional,
  unknown or mismatch, with the sentence it rests on. How well the posting was read (full, partial, none) is separate.
- **The page is deliberately plain.** Two tabs, Board and Tracker. The Board is the listing with its link, a few basic
  filters, and your own status on every listing (applied, applied to another role at the company, or not applied), read
  from the Google Sheet. The For you, OA and Insights tabs, the number tiles, saved searches and the extra filters were
  removed on 18 Dec 2026 and are kept in `archive/site-v1/` with notes on putting each back. `site/elig.js` is still
  built and checked on every refresh because the apply runs read it.

## Files

| Path | What it holds |
|---|---|
| `profile.json` | The candidate's dated facts. Edit this when they change; the target season and year live here too. |
| `data/ats_jobs.json`, `data/reed_jobs.json` | Last good read of employer boards and Reed. |
| `data/evidence.json` | Requirement sentences per posting, with when and how well each was read. |
| `data/links.json` | Short list links traced to the employer's posting. |
| `data/first_seen.json` | The day each role first appeared here ("new" on the site means this). |
| `data/sources.json` | The usual number of listings per source, for spotting a source that has broken. |
| `data/manual.json` | Roles added by hand. |
| `apps_script/Code.gs` | The Google Sheet backend for the tracker. Deployed by hand; holds no secrets in this repo. It also sends the sheet's Updates tab (company emails, from `fallback/Inbox.gs`; statuses from Claude reading each one, `fallback/CHECKING.md`) to the Tracker tab. |
| `apps_script/Push.gs` | Phone alerts for the home-screen app (Web Push from the sheet). |
| `site/app.js`, `site/app.css`, `site/sw.js`, `site/manifest.webmanifest`, `site/icons/` | The home-screen app layer; `pipeline/assemble.py` leaves them as they are. |
| `data/login.json` | Sign-in seen on particular application sites, where it differs from the usual for that system. |
| `fallback/` | The no-Claude job feed: `feed.py` (hourly via `job-feed.yml`, published on the `job-feed` branch), `rules.json`, the sheet scripts `JobFeed.gs` (Job Feed tab) and `Inbox.gs` (alert emails, Updates tab, daily digest) and `RUNBOOK.md`. |

## Tests

`python3 tests/run.py` runs the eligibility cases (`tests/eligibility_cases.json`: designed sentences plus real excerpts
labelled by hand) and the place, identity, text and crawler tests. Add a case whenever a posting is judged wrongly.
`node tests/page_check.js site` checks a built site. Python 3.9 or later; no packages to install.

## Keys

No key belongs in this repository. The Reed key is read from the file named by `REED_KEY_FILE` (default `../reed_key.txt`)
or the `REED_API_KEY` secret in Actions. `.gitignore` excludes key files, but a zip of the surrounding folder does not.

## Sign in with Google (no passphrase on each device)

`functions/api/[[path]].js` is a Cloudflare Pages Function. The Tracker's "Sign in with Google" button goes to
`/api/login`; Google sends back a signed ID token, the function checks it is the allowed Gmail address and sets a
400-day session cookie. After that the page sends its sheet calls (sync, updates, phone alerts) to `/api/gs`, and the
function adds the passphrase and forwards them to the Apps Script web app, so neither the address nor the passphrase
is on any device. Settings (Cloudflare Pages > claude-jobs > Settings > Variables and Secrets, Production):
`GS_URL`, `GS_PASS` (Secret), `GOOGLE_CLIENT_ID`, `ALLOWED_EMAIL`. Connecting by hand still works. Checks:
`node tests/test_signin.mjs`.
