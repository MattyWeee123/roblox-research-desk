# Roblox Research Desk

Ask Codex to **do market research** in this repository. The [operator instructions](AGENTS.md) guide one weekly study from all 50 games in the worldwide Top Earning list to one original game recommendation or an explicit decision to hold. A read-only local dashboard shows each worker, source review, blocker and estimated time remaining.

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

The Python collector handles the chart screen. **Codex and its workers handle video research, trend verification and the final proposal.** Running the start command by itself leaves the queue waiting for the agent. To schedule a study in another workspace, point a weekly Codex automation at this checkout and have it follow AGENTS.md. The schedule is separate from Git. Keep the local machine available for scheduled work.

## What the dashboard shows

The desk refreshes every two seconds. Expand a stage to see task IDs, descriptions, links, timestamps and the worker responsible. Click an activity entry to jump to its task. **Issues only** filters the event history, including failures that have since been resolved. Use the run picker for earlier studies.

| Stage | Checkpoints | Result |
| --- | ---: | --- |
| Collect Top Earning | 1 | Worldwide, all ages and devices, ranks 1–50 |
| Validate the earnings list | 3 | Verify 50 distinct games, compare against last week and preserve rank order |
| Review gameplay evidence | 250 | One identity check, three video slots and one short note per game |
| Find subjects and formats | 6 | Format discovery, rising topics, Roblox charts, TikTok, YouTube Shorts and Instagram Reels |
| Test the principles | 7 | Audit, independent readings, framework, format verification, required subject, gameplay application and player choice |
| Report the decision | 3 | One prototype and test when supported, otherwise an evidence report |

Percentages count completed checkpoints equally. A skipped source leaves the study **partial** and progress below 100%. Track both games with three reviews out of 50 and individual transcripts out of 150. Each review needs a distinct video, a timestamped YouTube link and a note recording the creator and upload date or age. Work between checkpoints is visible through agent updates. A warning appears after five minutes without a running update.

Time estimates use adjustable working durations from [plan.py](plan.py) and up to three parallel game or trend workers. Other stages are estimated sequentially. During pauses the desk shows remaining work. An overrun makes the affected ETA unknown until the worker updates the task. Treat estimates as planning aids. Cached data can validate in under a second.

## How reference games are selected

The collector takes ranks 1–50 directly from [Top Earning](https://www.roblox.com/charts?country=all&device=all&sortId=top-earning) worldwide across all devices and ages. Roblox orders qualifying experiences by Robux spent over the preceding seven days. A rank gives no spending amount or profit estimate. Keep all 50 in their original order, including games in the same genre.

[screen.py](screen.py) rejects incorrect filters, incomplete data, promoted rows and duplicate universe IDs. It compares only a compatible snapshot from exactly seven days earlier using Eastern dates. A missing week means a baseline. A new top-50 entry can be an older game. The desk checks the queue against the original chart when it is created, resumed and closed. Prior studies using a different method stay separate.

To check subjects against the secondary charts, use `python3 screen.py --context trending` or `--context new`. A `--context popular` reading can help with audience context. Establish longevity only from repeated dated observations. These lookups leave the earnings queue untouched.

## How the recommendation is made

Read [the decision procedure](METHOD.md). Reviewers first extract player decisions and falsifiable principles. The lead fixes criteria before two independent readings of each rank. `python3 desk.py principles RUN --worker NAME` takes JSON on stdin, counts each game once per principle and exposes unknowns and disputes. Use `--preview` for a read-only comparison. The checker has no language model and cannot infer meaning from a timestamp. The lead applies supported principles to a solo active incremental simulator. An action changes a saved project in view. The player picks a tool and sees its effect on the next attempt. The [decision check](METHOD.md#choose-one-decision) keeps one game. Only a verified subject and clip requiring production routing or a tactical counter can replace that choice at comparable cost. No automatic learning or genre score.

The lead finds a repeatable clip and a rising subject **before finalizing the game**. Preview the weekly requests offline below. Only explicitly authorized live calls may spend credits. Load provider exports with `--input FILE` for offline analysis.

```sh
python3 social.py --formats-only                       # Content Trends, 25 credits live
python3 topic_trends.py --today                        # Required topic research, 25 credits live
python3 topic_trends.py --check 'subject|alias' --prefer-format 'visual cue'  # Three platforms, up to 15
```

Use the free [format catalog](https://virlo.ai/trends) and [topic lists](https://virlo.ai/trending) too. The three platform searches require Roblox and the subject, with an optional visual preference. Check whether Virlo widened any filters. Review photo posts separately. A preferred format or a high view count cannot establish a match.

- [Verify the format](METHOD.md#check-the-format) using `python3 desk.py format RUN --worker NAME`. Compare creator participation and eligible clips against the same creator’s usual performance.
- [Verify the subject](METHOD.md#verify-the-required-subject) using `python3 desk.py subject RUN --worker NAME`. Require current growth and two independent organic Roblox creators posting about that exact subject within seven days. Both commands read JSON on stdin and accept `--preview`.
- **No verified subject means no recommendation.** Finish the report even when the four design and evaluation tasks are skipped. The dashboard shows the evidence, hold and partial progress separately. A verified subject lets the lead apply the fixed framework. Label format performance separately. Distribution stays organic on TikTok only.

## Connect Virlo

On macOS, copy a newly generated key from [Virlo](https://dev.virlo.ai/dashboard/api-keys) and run `python3 virlo_access.py import-clipboard`. This uses the free balance endpoint, stores the validated key in macOS Keychain and clears the copied token after a successful save. It does not replace an existing key. Check the connection with `python3 virlo_access.py check`. The process environment variable `VIRLO_API_KEY` takes precedence if set. No key is needed for offline plans or exports. Keep tokens out of chat, Git, shell arguments, automation instructions and dashboard notes.

All live queries require prepaid credit and confirmed automatic refills off. They share a [65-credit weekly limit](METHOD.md#virlo-access) in this checkout. Only the authorized weekly lead should spend it. No subscription or recurring payment is required.

## Recovery and privacy

- **Reopen or resume** with `python3 desk.py start`. It reuses today's run, including completed work. Inspect `python3 desk.py status RUN` and `python3 desk.py queue RUN`, replacing RUN with the ID. After a workflow revision the next start preserves the old run by ID, reuses verified same-day chart and video receipts, and reopens loop analysis under the new procedure.
- **Busy port**. Use `python3 desk.py view --port 8766` or pass the same port to start. To keep the server attached to a terminal, use `python3 desk.py serve` on a free port and stop with Ctrl+C.
- **Collection failure**. Read the specific error and try again. Use `python3 desk.py start --fresh` to recover from invalid same-day data before a shortlist is locked. Investigate changed chart definitions before comparing weeks. Public endpoints can change.
- **Interrupted worker**. Confirm it stopped. Reclaim the task with `python3 desk.py mark RUN TASK running --worker NAME --takeover --note 'Previous worker disconnected'`. Other workers can continue independently. [AGENTS.md](AGENTS.md) covers retries and missing evidence.
- **Privacy**. The server listens on the loopback interface. Anyone with local access to that address can read the dashboard. The ignored `.desk/` directory holds snapshots, progress, public links and a server log. Briefs stay in chat by default. Use `finish RUN --report FILE` only if a local copy was requested. Never commit raw transcripts, personal data, secrets or local research. Lessons and selection changes require separate approval.

## Development checks

```sh
python3 -m unittest discover -s tests -v
python3 screen.py --check-live   # Optional network check, no saved snapshot
```

The test suite uses synthetic data and temporary local ports. The browser UI is plain HTML, CSS and JavaScript. Worker updates use file locks and atomic writes to preserve concurrent progress.
