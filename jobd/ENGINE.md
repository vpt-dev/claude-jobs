# jobd engine guide

jobd is the local job-hunt engine (Job system 2.0). It runs on an always-on Mac **alongside** the current
system and replaces nothing: the Claude apply threads, the list poller, the alert feed, the watcher, the
Claude Jobs sheet and the site keep running untouched. jobd only reads their files. Nothing switches over
without Veer's say.

This file is what Claude, the local model and Veer read to understand the engine. `tests/test_jobd.py`
fails if a `jobctl` command is missing from the command table below.

## Where things live

| What | Where |
| --- | --- |
| Code | `jobd/` in this repository |
| Data (personal, never in git) | `JOBD_HOME`, default `~/jobd-data` |
| Database | `~/jobd-data/jobd.sqlite` |
| Live status for Claude and the phone | `~/jobd-data/state/status.json`, `~/jobd-data/state/today.md` (rewritten every tick) |
| Command inbox | `~/jobd-data/inbox/*.json`, results in `~/jobd-data/inbox/done/` |
| Schedule | launchd agent `com.vptdev.jobd.tick` (every 5 minutes), installed by `tools/install_jobd_mac.sh` |

## Safety rules built into the code

- `submit_mode` is locked to `review`: jobd fills forms but never presses a final Submit. Veer approves each
  application on a review card. `jobctl set submit_mode ...` to anything else is refused.
- Personal data stays in `JOBD_HOME`. This repository is public.
- Every change records who made it (`veer`, `claude`, `local-model`, `jobd`, `schedule`) in the `events` table;
  `jobctl history` lists them.

## Tables

| Table | Holds |
| --- | --- |
| `roles` | every role jobd knows: company, title, url, application system, login, state, reason, score |
| `applications` | applications from any origin: `legacy-log` (copied from auto-apply/log.tsv), `jobd` |
| `answers` | the answer bank: question, normalised form, answer, company, approved |
| `events` | decision and change log (who, what, why) |
| `handoffs` | notes between the local model, Claude and Veer |
| `conversation` | what Veer said to each assistant, so the other can catch up |
| `cards` | review cards: one per prepared application, with every field, its answer and source |
| `settings` | `paused`, `submit_mode`, `review_expiry_hours`, `parallel_with_legacy`, `rules.*` |

## Commands

Run from the repository root: `python3 -m jobd.jobctl [--as ACTOR] COMMAND ...` (ACTOR defaults to `veer`).

| Command | What it does |
| --- | --- |
| `status` | counts, pause state, last runs, recent errors, open handoffs |
| `queue` | roles waiting to be filled or reviewed |
| `explain TERM` | everything about a company or role key: roles, applications, decisions |
| `pause` / `resume` | stop or restart all jobd work (logged) |
| `get KEY` | read a setting, e.g. `rules.no_quant` |
| `set KEY JSON` | change a setting, e.g. `set rules.us_software_only false` (logged; `submit_mode` locked) |
| `import --log F --answers F --feed F` | read-only copy of the current system's records (safe to re-run) |
| `answer "QUESTION" --company C` | look a question up in the answer bank: saved, near or new |
| `answer-add "QUESTION" "ANSWER" --company C` | save an answer Veer approved |
| `handoff add TEXT --to claude` / `handoff list` / `handoff done ID --result TEXT` | notes between assistants |
| `say TEXT` | add a line to the shared conversation log |
| `history --actor A` | recent changes and notes |
| `snapshot` | rewrite `state/status.json` and `state/today.md` |
| `inbox` | run queued command files from `inbox/` |
| `tick` | what launchd runs: re-import the legacy log and answers (settings `legacy_log`, `legacy_answers`), inbox, then snapshot |
| `plan URL --company C --title T --json F` | build a review card for a Greenhouse job from its public API (no browser, nothing sent); `--json` uses a saved API answer |
| `cards --state S` | list review cards (planned, review, approved, submitted, skipped...) with counts of new and near answers |
| `card ID` | one card: every field, the answer, where it came from, and what still waits on Veer |
| `card-answer ID FIELD VALUE` | set one answer (field id or label); it is saved to the answer bank |
| `approve ID` | Veer only: approve a filled card with no open required questions; only then may it be submitted |
| `fill ID --show` | open the card's form in Chrome (profile in `JOBD_HOME/chrome-profile`), fill it, screenshot it, stop before Submit; card -> review |
| `submit ID --show` | approved cards only: re-fill, check every value matches the card, press the form's Submit, confirm; CAPTCHA/security code -> blocked + handoff |
| `skip ID --reason R` | drop a card |
| `ask-local PROMPT --model M` | ask the local model (Ollama at `OLLAMA_URL`, model `JOBD_LOCAL_MODEL`); both sides logged |

## Driving jobd from Claude

- **Read state:** with folder access to `~/jobd-data`, read `state/today.md` and `state/status.json`.
- **Run a command (Remote Control):** `cd ~/claude-jobs && python3 -m jobd.jobctl --as claude status`.
- **Run a command (folder access only):** write `~/jobd-data/inbox/<time>-<name>.json` containing
  `{"actor": "claude", "argv": ["pause"]}`; the next tick (within 5 minutes) runs it and writes the result to
  `inbox/done/<same name>`.
- **Review in chat (current way of working):** Veer does everything by chatting with Claude; the site is
  read-only. Claude runs `plan` and `fill`, shows Veer the card (`card ID`: every question, answer and source,
  new ones first), applies his edits with `card-answer`, and runs `--as veer approve ID` then `submit ID` only
  when Veer has said to submit that card in his own words.
- **Start of every Claude session on jobd:** read `state/today.md`, then `jobctl handoff list`.

## Status

Phase 1a: database, read-only import, answer bank, jobctl, snapshot, inbox, launchd tick.
Phase 1b: review cards planned from the Greenhouse boards API (`rules.py` answers from facts, rules and the bank;
answer sources: profile, policy, saved, near, new, skip). Personal facts live in `JOBD_HOME/facts.json`
(template `jobd/facts.example.json`).
Next: the browser filler that fills a card's form and stops before Submit, then the review page.
