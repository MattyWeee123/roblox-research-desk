# Roblox Research Desk handoff

**Status as of December 15, 2026 in New York**

The v12 code is in commit `a97695bbbdfe`. The last live study used v11 and is closed. Its recommendation was withdrawn. **No game is selected.** The v12 results so far come from an offline replay and tests. A fresh live v12 study has not run.

## Start here

- On the original Mac, open `~/Documents/roblox-research-desk`. It contains the Git checkout and the local research history. Use this checkout to continue the work.
- [GitHub repository](https://github.com/MattyWeee123/roblox-research-desk) · [Operator instructions](AGENTS.md) · [Method and input schemas](METHOD.md) · [Setup and dashboard](README.md)
- Read the operator instructions before running anything. A handoff, status request or code review does not authorize a new study. Research runs only on the user's request. No recurring jobs or automatic refills.

From the repository root, these commands inspect the project without starting research or spending credits.

```sh
git status --short --branch
python3 -B -m unittest discover -s tests
node --check web/app.js
python3 -B desk.py status
python3 -B desk.py view --port 8765
```

Open the [local dashboard](http://127.0.0.1:8765/). A new clone has no local runs. On the original Mac, eight runs were present at handoff. The last run is `20261216-013150-a415`. Run IDs are UTC. A completed task percentage records workflow checkpoints only.

## Project goal and decisions

The project helps choose one original Roblox prototype for organic distribution. It keeps the game-design study, cultural subject and marketing format separate.

1. **Study game loops.** Freeze the worldwide, all-device, all-age Top Earning ranks 1–50 in published order. Review three independent, timestamped gameplay sources per game. Use parallel workers for independent research. Record the action, feedback, retained change and next choice with sources. Two reviewers code each proposed principle. Keep disputed or unsupported observations explicit.
2. **Discover subjects on Roblox.** Review game names, descriptions, emotes and variants in context. Rank subjects by distinct listed owners with direct references on Top Trending or Up & Coming, counting each owner once across both charts. The subject is a cultural reference. A skit structure such as “In This Town” is a marketing format.
3. **Freeze the order before social checks.** Run `desk.py rank` as described below. The greatest observed owner count leads. Ties stay tied. No observed rising-chart mentions means no selection. Never substitute an analyst's choice, weight social data into the ranking or assign a numerical popularity cutoff.
4. **Validate separately.** Virlo supplies observations about TikTok, Instagram Reels and YouTube Shorts. Report original versus recovered dates, exact search scope, direct versus uncertain uses, and missing coverage. Changing social data cannot change the frozen leader. Indexed video counts do not measure all viewers or player growth.
5. **Propose only when supported.** Use `receipt.selection` from the script. If `selected` is empty, give the comparison and stop before proposing a game. A sole leader may still have weak cultural evidence. Explain that uncertainty. The current design framework is an active solo incremental simulator with a phone-friendly action, visible saved progress, an earned tool choice and immediate replay. Plan seven days of organic TikTok distribution with no ad spend. Research does not authorize building, publishing, posting or purchasing.

## What failed and what to check first

In v11, an analyst entered Huss Huss Huss as `focus` and supplied the summary. Replaying the same inputs reproduced that opinion. Huss had one rising-chart owner and tied for seventh. Removing all the social evidence left the old recommendation unchanged. The dashboard now marks it withdrawn.

The v12 replay still ties BedWars and One Block at three owners each. Both are game modes and share a minigame listing. The second review classified 119 missed literal matches, adding 13 direct references. Only one added a rising-chart game. The tie remained. **The next unresolved issue is how reviewers distinguish a cultural subject from a mechanic.** Discuss that definition before changing the ranking method. Review ambiguous terms consistently across the pool and preserve the alternative readings.

Other limitations matter for any new study.

- All 150 cited timestamps had matching local caption cues at audit time. That verifies the citations. It cannot prove that each passage was read in context or that channels were independent. The 50 older loop notes were generic and the six principle comparisons could not be reconstructed. Recheck them before relying on them.
- Only 8 of 87 representative games had complete paired weeks of activity. Do not infer whole-subject growth from those games.
- The old short-video comparison used uneven date recovery. Counting only original provider dates reversed the Huss versus Squishy lead. Distinguish metadata and cover checks from playback.
- v12 has regression tests for rank overrides, ties, missing or inconsistent evidence, and changed snapshots. The inventory, meaning of a mention, account identity and creative fit still require judgment. A separate live v12 validation is outstanding.

## Files and verification

| Location | Purpose |
|---|---|
| `desk.py`, `tracker.py`, `plan.py` | CLI, run state, rank lock, validation, task dependencies and generated report |
| `screen.py`, `evidence.py` | Earnings sample, caption references and paired classifications |
| `roblox_phrases.py`, `roblox_trends.py`, `activity.py` | Chart and emote collection, literal matching, game searches and player histories |
| `relative.py` | Roblox-only ordering, selection, coverage, validation and report rendering |
| `culture.py`, `weekly_topics.py`, `short_evidence.py`, `virlo_access.py` | Provider queries, weekly receipts, date provenance and guarded prepaid access |
| `dashboard.py`, `web/`, `tests/` | Local dashboard, browser UI and regression tests |
| `.desk/runs/`, `.desk/withdrawals/`, `.desk/handoff/` | Local-only run history, corrections and audit bundle. Preserve these directories. |

At transfer, 198 tests passed and the offline replay passed from the moved checkout. The original Mac has the audit report at `.desk/handoff/Roblox-decision-audit.md`. To reproduce the offline checks there, run the following from the repository root.

```sh
audit_dir="$(mktemp -d)"
python3 -m zipfile -e .desk/handoff/Roblox-v12-audit.zip "$audit_dir"
python3 -B "$audit_dir/offline-check.py" "$PWD"
```

## When the user requests the next study

Follow [AGENTS.md](AGENTS.md) for the complete sequence. These are the main checkpoints, not a batch job.

- `python3 desk.py start` creates or resumes a study. Record the run ID. Check source reuse explicitly. Log actual starts and disclose reviews entered after the fact.
- Complete the Roblox scan, searches and activity checks. Prepare the full candidate array using [the ranking schema](METHOD.md#freeze-the-roblox-order).
- Run `python3 desk.py rank RUN --preview < candidates.json`. Resolve every unclassified literal hit, then submit the same command without `--preview`. Use the actual run ID in place of `RUN`.
- Only after the lock, validate the leaders with the permitted provider calls. Use one coordinator for prepaid queries. Check balance and refill settings before use. Credentials belong in macOS Keychain or the supported environment variable. Never place keys in chat, source files, Git or documentation.
- Complete the format and validation stages. Submit `python3 desk.py subject RUN --worker Coordinator --preview < validation.json`, then remove `--preview` once checked. The validation payload cannot set the candidate list, selection or summary.
- Finish via `python3 desk.py finish RUN --worker Coordinator` after the required checkpoints. The official report is regenerated. Optional analyst notes remain separate. Never turn a hypothesis into persistent learned guidance without the user's explicit approval.

Keep private evidence under the ignored local data directory. Review staged files before any public push.
