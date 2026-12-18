# Job-alert email feed

Turns Veer's job-alert emails (LinkedIn, Indeed UK, csjobs.ca, Glassdoor, RateMyPlacement, company talent communities)
into applications on the employers' own sites. LinkedIn, Indeed, Glassdoor and csjobs.ca pages are never opened: only
the email text is read.

State lives in `/mnt/project-files/auto-apply/` (the project's shared folder), not in this repository.

## Daily run (about 10:00 UK time), done by a Claude session with the Gmail connector

1. **Find unread-by-us emails.** Gmail search `label:"Job Alerts" -label:"Job Alerts/Done" after:2026/12/01`
   (also `from:(ratemyplacement OR higherin OR csjobs.ca OR glassdoor) -label:"Job Alerts/Done" after:2026/12/01`
   for senders the Gmail filter does not label). Skip any id already in `alerts_seen.tsv`.
2. **Save them.** For each message, `get_message` (plain text) and write one JSON line
   `{"id", "date", "sender", "subject", "body"}` to a scratch `emails.jsonl`.
3. **Export applied companies.** Read the Claude Jobs sheet `Applications!A:A` and write the names, one per line, to a
   scratch `applied.txt`.
4. **Harvest.** `python3 -m alerts.feed harvest emails.jsonl --applied applied.txt`. This parses every email, drops
   new-grad, senior, quant, PhD, non-tech, non-summer-2027 and agency roles, skips companies already applied to, writes
   leads to `alert_leads.tsv` and only then records the email ids in `alerts_seen.tsv`.
5. **Label.** Add the Gmail label `Job Alerts/Done` to every id the harvest printed under `read` (and to any id that was
   already in `alerts_seen.tsv` but unlabelled). Never mark emails read or archive them.
6. **Resolve from the site.** `git pull` this repo (the site data is refreshed daily), then
   `python3 -m alerts.feed resolve`. Leads whose employer posting is on the claude-jobs site are queued to
   `alert_queue.tsv` (one per company, SWE first; Summer 2027 or undated; not a site mismatch).
7. **Look up the rest.** `python3 -m alerts.feed lookups` lists leads not on the site. For each, web-search the company's
   careers page and the title; accept only the employer's own domain or ATS (Greenhouse, Lever, Ashby, SmartRecruiters,
   Workday, ...). Prefer that company's Software Engineer intern if one exists. Check the posting is Summer 2027 and
   does not exclude Veer, then `python3 -m alerts.feed manual KEY URL "TITLE"`. Not found, or not eligible:
   `python3 -m alerts.feed drop KEY "reason"`. A lookup that fails today may be retried once after three days.
8. **Hand over.** The apply loop (see `auto-apply/PLAYBOOK.md`) takes `alert_queue.tsv` rows after the dated For you
   roles and applies under the usual rules: Gmail duplicate check right before submit, log.tsv, the Sheet, answers.tsv
   and the written-answers PDF.

## Files

| File | What it holds |
|---|---|
| `alerts_seen.tsv` | Every email id read: id, date, sender, companies found. An id here is never read again. |
| `alert_leads.tsv` | One row per role (key = company + title): source email, status, note. |
| `alert_queue.tsv` | Roles ready to apply to, in the `apply_queue.tsv` column format, group `A`. |

Tests: `python3 tests/run.py` (cases in `tests/test_alerts.py`). Add a fixture whenever a new alert format appears.

## Hourly list poll (the roles Discord job bots post)

Most CS-career Discord job bots repost the SimplifyJobs, vanshb03 and speedyapply GitHub lists. The site reads those
lists once a day; `alerts/lists.py` reads them every hour so a new role reaches the apply loop within the hour.

1. Export applied companies (`Applications!A:A` of the Claude Jobs sheet) to a scratch `applied.txt`, as in step 3 above.
2. `git pull`, then `python3 -m alerts.lists poll --applied applied.txt`. It downloads the intern lists, skips every
   listing id already in `lists_seen.tsv`, applies Veer's rules (internship, Summer 2027 or undated, UK/Canada/US, US
   software engineering only and never citizens-only, data roles only where the company has no software intern role,
   one role per company, not already applied or queued) and appends kept roles to `alert_queue.tsv` (group `A`).
   Roles whose list link is a short link or job board print as `LOOKUP`; find the employer posting and use
   `python3 -m alerts.feed manual KEY URL "TITLE"` as in step 7, or `drop`.
3. If anything printed `QUEUED`, tell the apply thread how many rows were added.

The first run records every current listing as seen and only considers listings posted in the last two days.

What the apply log rules out (`feed.log_blocks`, used by the poll and by the email steps): an application, a role still
waiting in the queue, a `skipped:duplicate` or Veer's own `skipped:veer` block the whole company (`dup:`); an attempt
waiting on Veer (`later:sign-in`, `later:question`, ...) holds the company's new roles as `wait:<what>`; a
`skipped:citizenship` or `skipped:sponsorship` filters only the company's US roles. Any other skip (field, dates,
closed, error) rules out that company + title alone, so the company's next role is queued. A company's runner-up
role in one poll is kept as an `alt:` lead.

### YC startups (Work at a Startup)

`startups.py` runs hourly in GitHub Actions (`.github/workflows/startups.yml`, at :04) because the Claude cloud
container can't reach ycombinator.com. Each hour it reads the public jobs pages of as many hiring YC companies as fit
in 14 minutes, the ones read longest ago first (YC slows its replies, so that is about 230 to 370 of ~1,470; every
company comes round every 4 to 7 hours), keeps internships and co-ops, and commits them to `yc.json` on the `startups-data` branch
(not main, where every commit starts a Cloudflare Pages build). The poller reads that file as list `yc`: the usual rules
apply, plus "US citizen/visa only" counts as citizens-only in the US, and a YC posting up for over six months is
skipped as an earlier cycle. Work at a Startup shows the same postings behind a sign-in, so this covers it.
Applying to a YC posting needs a YC account (Google sign-in works).

swelist.com needs no feed of its own: it republishes the SimplifyJobs lists that this poller already reads.
Wellfound blocks automated reading (robots.txt disallows its job pages and it runs a bot check), so it is covered
by Wellfound's own job-alert emails, which land under the "Job Alerts" Gmail label like the other alerts.
