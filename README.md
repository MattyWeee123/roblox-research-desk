# Roblox Research Desk

Ask Codex to **do market research** in this repository. The [operator instructions](AGENTS.md) guide one weekly study from a worldwide Roblox chart sample to five original game proposals. A read-only local dashboard shows each worker, source review, blocker and estimated time remaining.

## Open the desk

Use macOS or Linux with Python 3.9+, time zone data and curl. No package installation, API keys or public web server are required.

- **In Codex** open this project and say “Do market research.” The agent starts the dashboard and continues through the research brief. Say “Show research progress” to inspect an existing run.
- **On a Mac** double-click [Open Dashboard.command](Open%20Dashboard.command) to view current or previous runs. This does not start research.
- **From a terminal** run the commands below from this directory. The default address is [127.0.0.1:8765](http://127.0.0.1:8765/).

```sh
python3 desk.py view --open    # Start or reopen the monitor
python3 desk.py start          # Screen charts and print the run ID and reference list
python3 desk.py status         # Show the latest checkpoint for each task
```

The Python collector handles the chart screen. **Codex and its workers handle video research, trends and proposals.** Running the start command by itself leaves the queue waiting for the agent. To schedule a study in another workspace, point a weekly Codex automation at this checkout and have it follow AGENTS.md. The schedule is separate from Git. Keep the local machine available for scheduled work.

## What the dashboard shows

The desk refreshes every two seconds. Expand a stage to see task IDs, descriptions, links, timestamps and the worker responsible. Click an activity entry to jump to its task. **Issues only** filters the event history, including failures that have since been resolved. Use the run picker for earlier studies.

| Stage | Checkpoints | Result |
| --- | ---: | --- |
| Collect Roblox charts | 12 | Six lists on two devices, 50 positions per list |
| Select reference games | 3 | Data checks, week-over-week comparison and six distinct games |
| Review gameplay evidence | 30 | One identity check, three video slots and one short note per game |
| Check emerging formats | 3 | Roblox, TikTok and YouTube signals |
| Compare mechanics and ideas | 4 | Evidence audit, patterns, wider concept pool and ranking |
| Prepare five proposals | 7 | Five hypotheses, an evaluation plan and a dated brief |

Percentages count resolved checkpoints equally. A skipped source counts toward progress and leaves a **partial** result. Only linked, completed video reviews count toward the transcript total. Work between checkpoints is visible through agent updates. A warning appears after five minutes without a running update.

Time estimates use adjustable working durations from [plan.py](plan.py) and up to three parallel game or trend workers. Other stages are estimated sequentially. During pauses the desk shows remaining work. An overrun makes the affected ETA unknown until the worker updates the task. Treat estimates as planning aids. Cached data can validate in under a second.

## How reference games are selected

The collector checks the first 50 positions on [Roblox Charts](https://www.roblox.com/charts?country=all&device=high_end_phone) for Standard Phone and Computer worldwide. It rejects incomplete lists, inconsistent filters, promoted rows, duplicate game IDs within a list, mismatched dates and changed chart definitions compared to the prior week.

| Ranking signal | Priority |
| --- | ---: |
| Top Earning | 30% |
| Up-and-Coming | 25% |
| Top Revisited | 20% |
| Top Trending | 15% |
| Fun with Friends | 10% |
| Most Popular | Comparison only |

A rank earns `(51 − rank) / 50` credit. Average both device credits before weighting. Absence from a list earns no points and leaves the real value unknown. These are research priorities. They cannot establish profit or the effect of a mechanic.

[screen.py](screen.py) joins universe IDs and compares only a compatible snapshot exactly seven days earlier, using Eastern dates. Without it, record a baseline. A top-50 entry can be an older game. Selection favors a recent earner, a comparison in the same genre, repeat play plus spending, recent growth, social play and a chart entrant. Fill missing roles from eligible games with at most two per genre.

## Recovery and privacy

- **Reopen or resume** with `python3 desk.py start`. It reuses today's run, including completed work. Inspect `python3 desk.py status RUN` and `python3 desk.py queue RUN`, replacing RUN with the ID. Older runs remain accessible by ID.
- **Busy port**. Use `python3 desk.py view --port 8766` or pass the same port to start. To keep the server attached to a terminal, use `python3 desk.py serve` on a free port and stop with Ctrl+C.
- **Collection failure**. Read the specific error and try again. Use `python3 desk.py start --fresh` to recover from invalid same-day data before a shortlist is locked. Investigate changed chart definitions before comparing weeks. Public endpoints can change.
- **Interrupted worker**. Confirm it stopped. Reclaim the task with `python3 desk.py mark RUN TASK running --worker NAME --takeover --note 'Previous worker disconnected'`. Other workers can continue independently. [AGENTS.md](AGENTS.md) covers retries and missing evidence.
- **Privacy**. The server listens on the loopback interface. Anyone with local access to that address can read the dashboard. The ignored `.desk/` directory holds snapshots, progress, public links and a server log. Briefs stay in chat by default. Use `finish RUN --report FILE` only if a local copy was requested. Never commit raw transcripts, personal data, secrets or local research. Lessons and weight changes require separate approval.

## Development checks

```sh
python3 -m unittest discover -s tests -v
python3 screen.py --check-live   # Optional network check, no saved snapshot
```

The test suite uses synthetic data and temporary local ports. The browser UI is plain HTML, CSS and JavaScript. Worker updates use file locks and atomic writes to preserve concurrent progress.
