# Roblox Research Desk · v12

[Project handoff and audit status](HANDOFF.md)

Ask Codex to **do market research** in this repository. The [operator instructions](AGENTS.md) guide one manually requested study from all 50 games in the worldwide Top Earning list to a comparison of observed cultural subjects and one original game idea when the evidence supports a playable use. A read-only local dashboard shows each worker, source review, blocker and estimated time remaining.

## Open the desk

Use macOS or Linux with Python 3.9+, time zone data and curl. The core workflow uses the standard library and a local server. The optional paid social data adapter needs an API key.

- **In Codex** open this project and say “Do market research.” The agent starts the dashboard and continues through the research brief. Say “Show research progress” to inspect an existing run.
- **On a Mac** double-click [Open Dashboard.command](Open%20Dashboard.command) to view current or previous runs. This does not start research.
- **From a terminal** run the commands below from this directory. The default address is [127.0.0.1:8765](http://127.0.0.1:8765/).

```sh
python3 desk.py view --open    # Start or reopen the monitor
python3 desk.py start          # Read Top Earning and print the run ID and reference list
python3 desk.py status         # Show the latest checkpoint for each task
python3 desk.py sources RUN    # Print the dated source index, including gaps
```

Python collects earnings ranks, Roblox listings, emotes and player histories. **The script selects the Roblox lead before any Virlo validation.** Reviewers label source material and explain uncertainties. A tie produces no single selection. Running the start command by itself leaves the queue waiting for the agent. There are no recurring research jobs. Only a direct user request should start a study. Calendar windows measure activity and never trigger a run.

## What the dashboard shows

During active work the desk reads status every two seconds. This never launches research and stops on completion. Expand a stage to see task IDs, descriptions, links, timestamps and the worker responsible. Click an activity entry to jump to its task. **Issues only** filters the event history, including failures that have since been resolved. Use the run picker for earlier studies.

| Stage | Checkpoints | Result |
| --- | ---: | --- |
| Collect Top Earning | 1 | Worldwide, all ages and devices, ranks 1–50 |
| Validate the earnings list | 3 | Verify 50 distinct games, compare against last week and preserve rank order |
| Review gameplay evidence | 250 | One identity check, three video slots and one short note per game |
| Find cultural trends | 8 | Roblox charts and emotes, wording, player history, targeted social checks, formats and three platform reviews |
| Test the principles, format and subject | 7 | Audit, independent readings, framework, clip performance, subject rankings, gameplay application and player choice |
| Report the decision | 3 | One prototype and test when supported, otherwise an evidence report |

Percentages count completed checkpoints equally. A skipped source leaves the study **partial** and progress below 100%. Track both games with three reviews out of 50 and individual transcripts out of 150. Each review needs a distinct video, a timestamped YouTube link and a note recording the creator and upload date or age. Work between checkpoints is visible through agent updates. A warning appears after five minutes without a running update.

Time estimates use adjustable working durations from [plan.py](plan.py) and up to three parallel game or trend workers. Other stages are estimated sequentially. During pauses the desk shows remaining work. An overrun makes the affected ETA unknown until the worker updates the task. Treat estimates as planning aids. Cached data can validate in under a second.

## How reference games are selected

The collector takes ranks 1–50 directly from [Top Earning](https://www.roblox.com/charts?country=all&device=all&sortId=top-earning) worldwide across all devices and ages. Roblox orders qualifying experiences by Robux spent over the preceding seven days. A rank gives no spending amount or profit estimate. Keep all 50 in their original order, including games in the same genre.

[screen.py](screen.py) rejects incorrect filters, incomplete data, promoted rows and duplicate universe IDs. It compares only a compatible snapshot from exactly seven days earlier using Eastern dates. A missing week means a baseline. A new top-50 entry can be an older game. The desk checks the queue against the original chart when it is created, resumed and closed. Prior studies using a different method stay separate.

## How cultural references are found

The [Roblox scan](METHOD.md#start-with-roblox) starts without keywords and runs separately from the Top Earning 50. It follows available worldwide chart and weekly Marketplace emote pages, reports gaps and collects titles, descriptions and emote names. Review the source text and all phrase groups. The `observed_terms` index in `phrases.json` preserves isolated references and titles of any length. Record observed wording, sources, plausible alternative meanings and reasons for grouping variants.

The commands below update their own dashboard checkpoints. Between them, inspect `.desk/runs/RUN/roblox/`. Replace examples with observed terms and relevant universe IDs from `search.json`.

```sh
python3 roblox_trends.py RUN scan
python3 roblox_trends.py RUN search --term 'exact phrase' --term 'another phrase'
python3 roblox_trends.py RUN activity
python3 desk.py rank RUN --preview < candidates.json
python3 desk.py rank RUN < candidates.json
```

Use [the input schema](METHOD.md#freeze-the-roblox-order). Submit all reviewed game mentions and resolve missing matches before validating. The saved snapshot and inventory are fingerprinted. Rank and selection are computed again at submission and close. A change stops the report. You can also use `python3 relative.py DIRECTORY candidates.json` to rank an offline discovery snapshot without credentials.

### How to read the rankings

1. **Full discovery pool.** Count distinct listed owners whose games reference the subject on Trending or Up & Coming. Each owner counts once per subject across both charts. Sort by that count, keeping ties. Show all-chart breadth, sampled concurrent players and chart ranks separately. Keep single references and emote-only leads visible. Missing observations stay unknown.
2. **Comparable follow-up.** Show results side by side only for subjects with the same search effort. Review game descriptions for playable uses, tags and copies. Explain the representative games and show how ambiguous readings affect the result. [Statroblox](https://statroblox.com/ai) and [CCUCheck](https://ccucheck.com/docs/history) describe game activity. A game's audience cannot be attributed to one reference.
3. **Social evidence.** For TikTok, Instagram Reels and YouTube Shorts separately, report the distinct accounts with direct uses and the uncertain examples. Disclose dates, actual review depth, duplicate posts, promotions and unsearched subjects. Keep metadata readings distinct from playback. Compare prior and latest complete Monday–Sunday counts in Virlo's TikTok library and show the change. These are indexed video counts. Audience and creator growth need their own evidence.

There is no candidate cap, fixed popularity cutoff or combined score. A lead on one measure can trail on another. The [comparison procedure](METHOD.md#compare-subjects) keeps the full pool separate from deeper searches and explains the source of each judgment.

### Manual social checks

During `trend.topics`, only the coordinator uses [targeted Virlo lookups](METHOD.md#virlo-access). A platform lookup costs one prepaid credit. A weekly TikTok library query reserves up to five. Check prices, balance and refill status first. Use a fresh step number for each live command across both tools. The broad paid batch is disabled.

```sh
python3 culture.py --lookup tiktok search 'exact phrase'  # Offline preview
python3 weekly_topics.py 'exact phrase'                  # Offline preview
python3 culture.py --live RUN --step 1 --lookup tiktok search 'exact phrase'
python3 culture.py --live RUN --step 2 --lookup instagram search 'exact phrase'
python3 culture.py --live RUN --step 3 --lookup youtube search 'exact phrase'
python3 weekly_topics.py 'exact phrase' --live RUN --step 4
python3 culture.py --free  # Optional public context
```

Follow [the social review instructions](METHOD.md#check-current-social-reach) to merge dated receipts and check content. Record the repeatable marketing sequence separately from the subject people are posting about. Platform reviewers work in parallel. Regular YouTube gameplay transcript reviews remain separate.

## How the recommendation is made

Read [the decision procedure](METHOD.md). Reviewers extract player decisions and falsifiable principles. The lead fixes criteria before two independent readings of each rank. `python3 desk.py principles RUN --worker NAME` takes JSON on stdin, counts each game once per principle and exposes unknowns and disputes. Use `--preview` for a read-only comparison.

- Measure the [marketing format](METHOD.md#check-the-format) using `python3 desk.py format RUN --worker NAME` with JSON on stdin. Show actual clip results against comparable posts and flag missing baselines.
- Preview the [relative comparison](METHOD.md#compare-subjects) using `python3 desk.py subject RUN --worker Coordinator --preview < validation.json`. Check the sources and submit once without `--preview`.
- Only a sole leader can be proposed. Explain its fit and contrary evidence. A solo active incremental simulator lets players change a saved project in view, pick an earned tool and see its effect on the next attempt. The [decision check](METHOD.md#choose-one-decision) keeps one choice and one prototype. Support any substitute with an observed clip and comparable effort.
- Give the comparison and gaps even if no playable use is clear. A prototype recommendation includes a seven-day test with organic TikTok distribution only. Research does not authorize building, posting or paying for ads.

The generated report is sourced from the reviewed Roblox inventory. The validation input cannot specify a winner or summary. Markdown supplied via `--report` is kept in `analyst-notes.md` separately. Run-specific loop traces and coded source references are stored locally for audit. They never update learned design guidance.

## Connect Virlo

On macOS, copy a newly generated key from [Virlo](https://dev.virlo.ai/dashboard/api-keys) and run `python3 virlo_access.py import-clipboard`. This uses the free balance endpoint, stores the validated key in macOS Keychain and clears the copied token after a successful save. It does not replace an existing key. Check the connection with `python3 virlo_access.py check`. The process environment variable `VIRLO_API_KEY` takes precedence if set. No key is needed for offline plans or exports. Keep tokens out of chat, Git, shell arguments, automation instructions and dashboard notes.

All live queries require prepaid credit and confirmed automatic refills off. Only the coordinator makes [explicit manual calls](METHOD.md#virlo-access). The ledger prevents repeating a stage in the same run. No subscription or recurring payment is required.

## Recovery and privacy

- **Reopen or resume** with `python3 desk.py start`. It resumes an open run today. After closure a new request gets a fresh run ID. Inspect `python3 desk.py status RUN` and `python3 desk.py queue RUN`, replacing RUN with the ID. A compatible completed same-day study can supply the chart, transcript receipts, and completed principle checks. Roblox trend discovery and social checks reopen for each new study.
- **Busy port**. Use `python3 desk.py view --port 8766` or pass the same port to start. To keep the server attached to a terminal, use `python3 desk.py serve` on a free port and stop with Ctrl+C.
- **Collection failure**. Read the specific error and try again. Use `python3 desk.py start --fresh` to recover from invalid same-day data before the earnings snapshot is locked. Investigate changed chart definitions before comparing weeks. Public endpoints can change.
- **Interrupted worker**. Confirm it stopped. Reclaim the task with `python3 desk.py mark RUN TASK running --worker NAME --takeover --note 'Previous worker disconnected'`. Other workers can continue independently. [AGENTS.md](AGENTS.md) covers retries and missing evidence.
- **Privacy**. The server listens on the loopback interface. Anyone with local access to that address can read the dashboard. The ignored `.desk/` directory holds snapshots, progress, public links and a server log. The generated decision and per-run evidence receipts stay local. `finish RUN --report FILE` saves optional analyst notes separately. Never commit raw transcripts, personal data, secrets or local research. Lessons and selection changes require separate approval.

## Development checks

```sh
python3 -m unittest discover -s tests -v
python3 screen.py --check-live   # Optional network check, no saved snapshot
```

The test suite uses synthetic data and temporary local ports. The browser UI is plain HTML, CSS and JavaScript. Worker updates use file locks and atomic writes to preserve concurrent progress.
