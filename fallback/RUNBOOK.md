# If Claude runs out: the no-Claude job feed

Everything that **finds** jobs runs free on GitHub and in your Google account without Claude. Only the applying is by
hand. Your Claude Jobs sheet becomes the one place to look:

- **Job Feed** tab: every role worth applying to, from the board, the GitHub lists, YC startups, career sites *and*
  every job-alert email in your "Job Alerts" label, with one ★ pick per company and filter buttons. Hourly.
- **Updates** tab: what companies emailed you about your applications (received, online test, interview, rejected,
  offer, finish your application), newest first, with a link to each email. Hourly.
- **One email a day** (about 7am): what needs action, what changed, and the new ★ roles to apply to, with links.
  You no longer need to read the company or alert emails themselves.

## What keeps running on its own

| What | Where | How often | Cost |
|---|---|---|---|
| The board (lists, employer boards, eligibility) | `.github/workflows/crawl.yml` (and the Mac at 07:30 if it is on) | daily | free |
| Career sites with alerts switched off | `.github/workflows/watch.yml` (once PR 5 is merged; finds on the `watch-data` branch) | every 30 min | free |
| YC startups (Work at a Startup) | `.github/workflows/startups.yml` → `startups-data` branch | hourly | free |
| **The Job Feed** (board + live SimplifyJobs/vanshb03 lists + career sites + YC, your rules) | `.github/workflows/job-feed.yml` → `job-feed` branch | hourly at :47 | free |
| The sheet copying the feed in, reading alert and company emails | `fallback/JobFeed.gs` + `fallback/Inbox.gs` in the Claude Jobs sheet | hourly | free |
| Daily digest email to you | `fallback/Inbox.gs` (`sendDigest`) | daily, about 7am | free |
| LinkedIn/Indeed/Glassdoor alert emails → Alerts tab | `apps_script/Code.gs` (`setupAlerts`) | hourly | free |

No GitHub secrets or API keys are needed. The repository is public, so GitHub Actions minutes are free and unlimited.

What stops when Claude stops: the Claude scheduled tasks ("Intern list poll hourly", "Job alert feed daily") and
the automatic applying. Nothing needs switching off; they simply stop running.

## One-time setup of the sheet (about 3 minutes)

1. Open the **Claude Jobs** Google Sheet.
2. **Extensions > Apps Script**. On the left, click **+ > Script** and name it `JobFeed`.
3. Delete what is in the new file, paste in all of [`fallback/JobFeed.gs`](JobFeed.gs), and press **Save** (disk icon).
4. Add a second script the same way, named `Inbox`, and paste in all of [`fallback/Inbox.gs`](Inbox.gs). Save.
5. In the toolbar's function menu pick **setupJobFeed**, then **Run**. Google asks for permission the first time:
   **Review permissions > your account > Advanced > Go to (project) > Allow**. It needs to read the feed URL, edit
   this spreadsheet, read your Gmail (it never changes, labels or deletes mail), send you the daily digest, and run
   on a timer. The first run takes a minute or two.
6. Back in the sheet you have **Job Feed** and **Updates** tabs. Done: they refresh every hour and the digest arrives
   each morning. (Skip step 4 if you only want the feed.)

Optional saved views (Data > Filter views): in Apps Script click **Services (+)**, add **Google Sheets API**, then run
**addJobFeedFilterViews**. You get:
`1. Apply next (UK & Canada, one per company)`, `2. New in the last 2 days`, `3. Quick ones (no login needed)`,
`4. US software, one per company`, `5. Closing soon`.

It does not touch the Applications or Pipeline tabs; it only reads Applications to grey out companies you have
already applied to. To keep the feed in a separate spreadsheet instead, paste the script there and set `TRACKER_ID`
at the top to the Claude Jobs sheet's id (`1PeE7a4Wo3h4Q1Z5hGmpa_GoSuP5Pf_lbSB6C7PzZwVk`).

## Using it each day

- The filter buttons along the top (slicers) are clickable: **★ Pick, New, Country, Category, Fit, Login needed,
  Applied, Applied at company**. By default it hides roles you ticked and companies you already applied to.
- **★ Pick** marks the one role to apply to at each company (software first; data only where a company has no
  software role; UK/Canada over US). Filter ★ Pick to "★" for one row per company.
- **New** = first seen in the last 2 days. Apply to these first: being early matters most.
- **Login needed**: `no` (Greenhouse, Lever, Ashby…) is quickest; `yes` (Workday, iCIMS, Taleo…) needs an account.
- Click the **Apply link**, apply, then tick **Applied**. Ticked rows and **My notes** are kept forever, even after the
  role disappears from the feed (they show "gone").
- Autofill: the free **Simplify Copilot** Chrome extension fills most of Greenhouse/Lever/Workday forms from your CV.
- Your standard answers (phone, address, graduation dates, work rights) are in
  `auto-apply/answers.tsv` / `written_answers.pdf` in the project files; copy them into Simplify's profile once.
- Roles from alert emails show "email: <sender>" under Sources. Their links go to the board that sent them
  (LinkedIn, Glassdoor…); the posting itself has not been read, so Fit says Unknown.
- **Updates**: a status appears only after Claude has read that email ([`CHECKING.md`](CHECKING.md)); until then the row says
  "Not checked yet". Needs action = yes only when the email asks you for something you can still do. Tick **Done** once
  handled and it leaves the digest. Any company in Updates counts as applied in the Job Feed.
- To change the digest time, edit `DIGEST_HOUR` at the top of Inbox.gs and run **setupInbox** again.

## Changing the rules

Edit [`fallback/rules.json`](rules.json) on github.com (pencil icon, commit to main). The next hourly run uses it.

| Setting | Now | Example change |
|---|---|---|
| `types` | `["Internship"]` | `["New Grad"]` after you graduate, or both |
| `countries` | UK, CA, US | drop `"US"` |
| `us_software_only` | true | false to see US data/AI roles |
| `categories` | Software, Data & AI | |
| `terms_ok` | `{label}`, `{year} start` | filled in from `target` in `profile.json`, so leave it |
| `keep_days` | 120 | how long a role stays in the feed |

**For the next season change one line: `target` in `profile.json`** (for example `{"season": "summer", "year": 2028}`), and the
study dates above it if they have changed. The term rules, title filters and searches all read it (`season.py`). Lists
whose names hold a year (`Summer2027-Internships`) mostly rename themselves and GitHub forwards the old address; the
"Job system health" issue names any that stop, and it asks for the new season from July.

## When something looks wrong

- **Cell X1 of the Job Feed tab** says when it last refreshed and how old the feed is.
- **github.com/vpt-dev/claude-jobs/actions**: a red run means a workflow failed; GitHub also emails you. Open it,
  then **Re-run jobs**. To refresh by hand: Actions > Job feed > **Run workflow**.
- If the sheet stops updating: Apps Script > **Executions** shows the error. Run **refreshJobFeed** by hand to test.
- GitHub pauses scheduled workflows after 60 days with no commits. The daily board refresh commits every day, so
  this only happens if that stops too; re-enable from the Actions tab.
- Feed file (for anything else): https://raw.githubusercontent.com/vpt-dev/claude-jobs/job-feed/feed.csv
