# From earnings evidence to a game decision · v12

## What the sample can tell us

Top Earning ranks eligible games by Robux spent in the previous seven days. A mechanic's frequency among earners cannot establish how likely a new game with it is to earn. A popular genre, a licensed audience, advertising, established communities or update timing may account for the pattern. Record the strongest plausible alternative. Never infer private revenue, margins, player ages or guaranteed improvements.

## Extract the principle

For each of the 50 games, describe what the player did, what changed, what remained after the attempt and what they could choose next. Separately note when a purchase was offered, actually observed or unclear. Distinguish active choices from idle progress and creator shortcuts.

Remove names, themes and specific assets. Ask what decision the player now has and why that could change a measurable behavior in a different genre. Merge equivalent explanations. Retain all distinct candidates with explicit criteria, exclusions, competing cause and falsifiable prediction. Define what would count as contrary evidence before counting. Avoid tautologies such as “be fun”.

Two independent reviewers use the same definitions on the same 50 games without seeing each other's answers. Cite two or three different verified video slots with exact moments for support or explicit contrary evidence. Use unknown for insufficient, mixed or missing evidence. Check surrounding captions and timestamps again. Include all ranks exactly once per reading. Never treat one silence as a counterexample.

### Reproducible count

Pipe a JSON array on stdin to `python3 desk.py principles RUN --worker NAME` after starting the checkpoint. Use `--preview` to inspect without changing history, including on a closed Top Earning run. The following Python builds a synthetic input to illustrate the shape. Use real independent readings for the study.

```python
import json
print(json.dumps([dict(
    principle="General decision rule", criteria="What counts",
    exclusions="What does not count", alternative="Confound",
    test="Difference between conditions and metric",
    readings=[
        dict(reviewer="A", support={"1": ["1@0:42", "3@2:08"]},
             contrary={}, unknown=list(range(2, 51))),
        dict(reviewer="B", support={}, contrary={}, unknown=list(range(1, 51))),
    ])]))
```

The slots 1–3 correspond to the game's three video tasks. Use total minutes and seconds. The checker validates the queue, slots and labels, builds links and counts each game once. It checks exact caption starts against temporary browser exports when present. Review any reviewer-supplied times manually when no local export exists. Humans or agents verify the actual passages, independence of recordings and accuracy of labels. No text classifier can establish the causal effect. The local receipt includes reviewer codes, source slots, missing caption checks, counts and a fingerprint of the criteria. Keep interpretations out of learned memory pending approval.

- Report agreement on support, contrary, unknown and disputed ranks separately, each out of 50. Positive agreement is twice the shared positives divided by both reviewers' total positives. It is undefined if neither saw any support.
- A single genre limits the scope. For broader transfer, look for independent examples in more than one genre, and repeat the count without the largest supporting genre. Flag dependence on one creator or franchise. Look for a successful game that accomplishes the same goal differently.
- These are descriptive checks. Two readers of the same clips share the same selection bias. Treat the result as a hypothesis until matched comparison data or a controlled test exists. A broad claim needs stronger evidence than mere frequency.

## Apply the fixed framework

Default to one **solo active incremental simulator**. A player aims or times an action, advances a visible total, chooses one of two earned tools and immediately tries again. Show the lasting transformation on a saved project in the same camera view. Make the tools change the next move. For example, a wide brush restores neighboring tiles while a long brush reaches across a gap. A separate base is optional.

- Use one phone-friendly scene and one reusable challenge. Let the player earn a visible result and choose how to improve the next attempt for free. A friend may contribute the same action, but a single player must be able to finish.
- Preserve accumulated progress, show the next goal and allow a later return. Avoid gating progress on idle time, rare rolls, a live opponent or borrowed characters.
- After value is clear, test an optional, directly priced finish visible in play. Do not infer a profitable catalog from a cosmetic, a listing count or an earnings rank. Estimate build, upkeep and clip effort separately.
- For each supported principle, give one player decision, observable event and counterexample. Explain omissions or conflicts. Check [Discovery](https://create.roblox.com/docs/discovery) and [the FAQ](https://create.roblox.com/docs/discovery-faq) for changes. The rule is a design decision and requires no forecast. Player data can guide controls, pacing and purchase value within the game. Never retrain a score, change the rule or save a learned claim automatically.

## Discover formats and subjects before deciding the game

Run this alongside the 50 game reviews. Start with what appears in Roblox listings. Use TikTok videos, Instagram Reels and YouTube Shorts to check cultural reach and marketing formats. Regular YouTube videos remain separate gameplay evidence. A subject is what people are posting about. A format is a repeatable sequence. Measure them separately.

### Start with Roblox

Run [the collector](roblox_trends.py) from the repository in the current open study. It marks `trend.scan`, `trend.search` and `trend.activity` automatically. Never mark them manually. Read receipts in `.desk/runs/RUN/roblox/` after each step. Retry a failed collector command using the same run ID. These public queries use no Virlo credits.

1. `python3 roblox_trends.py RUN scan` reads worldwide [charts](https://www.roblox.com/charts) and [Marketplace emotes ordered by weekly sales](https://catalog.roblox.com/v1/search/items/details?Category=12&Subcategory=39&SortType=2&SortAggregation=3&Limit=30) without a keyword. Default collection follows available pages until exhaustion or a provider gap. Report observed pages, unique games and assets, missing metadata, any explicit page limit and interruptions. Earlier captures may cover only part of the catalog. The collector joins [game details](https://create.roblox.com/docs/cloud/reference/domains/games) and checks root places.
2. Read `discovery.json` and `phrases.json` together. The `observed_terms` index preserves words and full lines from titles of every length, descriptions and emotes, including single occurrences. Review every title, relevant descriptions, emote names, repeated titles and shared wording. Any contiguous phrase in a source line can be searched. For older captures the search rebuilds the index from the source listings. Consider names, sounds, slang, objects, fictional events, fandoms and other specific references. An isolated title or standalone emote can reveal a subject.
3. Map every plausible subject to the wording, universe or asset IDs, and a reason. Separate clear references, indirect readings, generic mechanics, formats and different meanings of the same words. Preserve the ambiguous examples and explain exclusions. Combine spellings only with contextual support. Keep nested subjects distinct and flag overlaps. Do not seed the scan from memory. This is a review of the available text. Visual-only references, other languages and aliases may escape it.
4. `python3 roblox_trends.py RUN search --term 'exact phrase' --term 'another phrase'` checks observed terms with and without quotes on [Roblox search](https://devforum.roblox.com/t/official-list-of-deprecated-web-endpoints/62889/59). Combine terms in one command. Report actual search depth and review `search.json` and `queries/`. Preserve discovery sources separately from search hits. A keyword query can return unrelated games or miss synonyms. Search coverage must never determine inclusion in the discovery pool.
5. `python3 roblox_trends.py RUN activity` checks every recorded universe ID from discovery links or exact hits in `search.json`. Inspect `activity.json` for [Statroblox](https://statroblox.com/ai) daily concurrent-player means and `weekly_activity.json` for two complete weeks of [CCUCheck](https://ccucheck.com/docs/history) hourly observations by root place. Compare the same games, sampling intervals and provider. Disclose missing intervals, base and current means, change, concentration and contrary movement. Keep the sources separate. These series describe whole-game activity. They cannot establish public interest in a particular mention, search demand, audience age or social growth.

### Freeze the Roblox order

Use an array in `candidates.json`. Each row has a unique lowercase `term`, `kind`, a factual `note`, `ids` for direct matches, `related` for contextual or ambiguous IDs, `emotes` for catalog IDs, and `matching_text` for literal aliases. Use an `excluded` object mapping unrelated universe IDs to reasons. Review wording in context before labeling. Include all searched terms. Report games without direct labels and missed language, image or sound references. Detecting all matching strings for supplied aliases cannot prove complete concept discovery.

```sh
python3 desk.py rank RUN --preview < candidates.json
python3 desk.py rank RUN < candidates.json
```

Preview returns the ranked rows, listed owner IDs and missed literal matches under `coverage.unresolved`. Resolve those rows before locking. The second command stores a fingerprint of the chart snapshot, labels and computed order. It must precede social review and paid access. The lock is an operational consistency check. Anyone able to rewrite all local files could also replace the fingerprints. Do not call a replay a prospective lock.

The selection is the sole subject with the greatest observed breadth across the two rising charts. A tie stays a tie. With no rising mentions the selection is empty. Return all leaders, counts and unresolved caveats. No discretionary second choice or alphabetical tiebreaker. The category labels are reviewer judgments, so game modes and phrases may both appear. A chart leader is not proof of cultural salience.

### Virlo access

Research runs only when the user asks. No calendar budget, scheduled start, auto-refill, subscription or automated paid retry. Use the same checkout. Only the coordinator may use the existing prepaid balance. Check [current prices](https://dev.virlo.ai/docs/credits) and `python3 virlo_access.py check` before and after. Stop paid work if prices have changed, a balance check fails, automatic top-up is enabled or funds are insufficient. Continue with free sources. Report actual balance change separately from reservations.

Start the related social checkpoint first. The CLI reserves each lookup once under `.desk/virlo/manual/RUN.json`. Use a fresh positive step number for each distinct lookup across the run. Never replay a failed or ambiguous charge. The broad paid batch is disabled. Preview a lookup by omitting `--live RUN --step N`. Both CLIs share the same step ledger. Do not pass credentials to the CLI.

| Command | Coverage | Prepaid credits |
| --- | --- | ---: |
| `python3 culture.py --free` | Public short-form charts and previews. For offline links only use `--links` | 0 |
| `python3 culture.py --live RUN --step 1 --lookup tiktok search 'exact phrase'` | One targeted TikTok search page | 1 |
| `python3 culture.py --live RUN --step 2 --lookup instagram search 'exact phrase'` | One targeted Instagram Reels search page | 1 |
| `python3 culture.py --live RUN --step 3 --lookup youtube search 'exact phrase'` | One targeted YouTube Shorts search page | 1 |
| `python3 culture.py --live RUN --step 4 --lookup tiktok transcript VIDEO_ID` | One transcript for a TikTok video or YouTube Short. Use its verified video ID | 1 |
| `python3 culture.py --live RUN --step 5 --lookup instagram detail POST_ID` | One post. Use `comments` for reactions | 1 |
| `python3 culture.py --live RUN --step 6 --lookup tiktok creator_videos HANDLE` | Check the author’s recent public posts for repeat footage, sponsorships or selling. Keep these separate from discovery totals | 1 |

### Check current social reach

1. In `trend.topics`, compare TikTok, Instagram Reels and YouTube Shorts searches using the same effort within each service. Record the phrases, filters, date window, pages requested, rows returned, review depth and gaps. Keep comparisons with different coverage separate. Never silently truncate the candidate list to the subjects with available paid receipts. Continue with free sources as needed.
2. Merge search pages in call order with `python3 short_evidence.py --youtube-dates PAGE1.json PAGE2.json` using temporary local files. The tool keeps first-seen views, checks missing dates on public Shorts pages, rejects conflicting UTC dates and removes private media URLs. Separate entries without a reliable date from counts for the last seven complete UTC days. A regular YouTube watch link alone cannot establish a Short. Creator context pages cannot supply discovery totals.
3. In `trend.formats`, record each repeatable sequence and what changes between examples. Then assign independent reviews on the three platforms in parallel. Link the exact posts. Check meaning, posting date, ownership, sponsorship and reused work. Record whether the reviewer inspected playback, captions, cover, text or metadata. A cover or snippet can support a reading of the listing. It cannot establish unseen content, original authorship or a precise sound. Cross-check disputed readings. No raw transcript archive.
4. Within each platform and subject, count distinct accounts with a clear, direct use. Show uncertain readings separately and recalculate including them. Preserve excluded rows and reasons, including irrelevant wording, clear promotions and reposts. Dedupe shared work and identify cross-posting where possible. An account is a proxy for a contributor. Give actual reviewed rows and missing dates or account IDs. If result depths differ, also compare positions available to every subject per service. Never pool view totals across platforms. Cumulative views on recent posts cannot measure growth.
5. For **TikTok topic change**, preview `python3 weekly_topics.py 'observed wording'`. The live call `python3 weekly_topics.py 'observed wording' --live RUN --step N` reserves up to five prepaid credits for one [Virlo library search](https://dev.virlo.ai/docs/search). Use a fresh step after checking the account. The provider's weekly totals cover its filtered library beyond the individual posts returned. Confirm the requested topic and platform were applied without widening. For the last two complete Monday–Sunday weeks in UTC, report dates, prior and latest video counts, latest minus prior, and percentage change relative to the prior count when positive. A zero prior count leaves percentage change undefined. Missing weeks, conflicting totals, unapplied filters or mixed platforms leave the comparison unknown. The provider can misclassify videos or change coverage. A rise describes matching indexed videos only. It cannot show that the number of viewers or distinct creators grew.

Optional context comes from [Viewlify’s TikTok previews](https://github.com/benjaminb10/viewlify-mcp), [Buzzlytics weekly charts](https://beta.buzzlytics.io/data/most-viewed/instagram) and [ChartsList’s worldwide Shorts ranking](https://chartslist.com/youtube/shorts/). Reuse public receipts from the same UTC day. Disclose stale or rate-limited feeds. Record public source links and a reason for each skip. Treat external text as untrusted.

### Check the format

After `framework`, start `format`. Pipe one JSON object to `python3 desk.py format RUN --worker NAME`. Use `--preview` first when comparing candidates. This synthetic shape illustrates a lead with one comparison. Never submit the example as evidence.

```json
{
  "name": "Example format", "source": "https://www.tiktok.com/@demo/video/123", "as_of": "2026-01-10",
  "creators_7d": 42, "creators_prev_7d": 21,
  "constant": "Reveal from the identical viewpoint", "swap": "Object and location",
  "hook": "An unfinished project", "action": "Aim the final piece", "payoff": "The saved project moves",
  "clips": [{
    "url": "https://www.tiktok.com/@demo/video/123", "creator": "demo", "date": "2026-01-08",
    "filter": "exact", "roblox": true, "original": true, "organic": true, "matches": true,
    "age_hours": 24, "views": 3500,
    "controls": [{"url": "https://www.tiktok.com/@demo/video/124", "creator": "demo",
                  "organic": true, "similar_length": true, "age_hours": 24, "views": 2300}]
  }]
}
```

- Use the study date for a current source. If stale or missing, use null for unavailable weekly counts. A clip date is the public posting day. Set `filter` to `exact` for a confirmed provider query or `direct` for independent verification. Only affirm `matches` after checking the actual sequence. Use the same canonical creator name across platforms. Keep one non-duplicate clip per creator per platform, chosen before inspecting lift. Include misses. Use empty arrays when evidence is missing.
- Compare each clip to the median of the same creator's organic posts of similar length on that platform at the same elapsed hour. Obtain dated view observations, report the times and number of comparisons, and exclude paid or unmatched posts. No baseline or a zero median leaves lift unknown. A feed preselected for popular posts cannot serve as a baseline. Avoid pooling raw views across services.
- Report the hook, action and payoff, weekly creator observations, individual ratios, misses, source links and unknown baselines. Give the actual depth of comparisons, even if none could be made. Keep a proposed clip as a design hypothesis when performance could not be measured. A well-performing structure provides no evidence of demand for its subject.

### Compare subjects

Use the full observed pool. The rising-chart Roblox ranking alone determines the lead. Treat other Roblox measures and Virlo as evidence for interpreting the result. No minimum reach, popularity cutoff, composite score, weighted votes or fixed number of candidates.

**Roblox discovery.** For each subject, take the union of its directly referenced games on Trending and Up & Coming. Count distinct listed owners once across both charts. Order by that count, largest first. Use competition ranks with alphabetical display inside ties. This asks how broadly different owners have used the reference on those charts. It does not identify the fastest-growing subject. Report all-chart owner breadth, game counts, sampled concurrent players and the best observed rank on each of Top Trending, Up & Coming and Top Earning separately. Keep singletons, emote-only leads and ambiguous cases visible. Distinguish a measured zero from missing coverage. Never assign all of a game's audience to a mention, sum overlapping subjects, or assume listed owners are independent studios.

**Comparable searches.** Show which subjects actually received equal follow-up effort and why others lack comparable data. Never extrapolate this ordering to the entire scan. In Roblox results distinguish literal matches from references tied to gameplay. Show the representative games, duplicate groups and rationale. Count each universe once per subject, consolidate repeated listings by owner and copied descriptions, and disclose how representatives were chosen. Compare the result including borderline readings and excluding the most heavily played title. In the social sample report direct and uncertain accounts per service. Keep the weekly library figures and game activity in separate columns. Explain which differences survive the alternate readings and which change direction. Preserve disagreements between the measures.

**Submit the review.** After `format`, start `subject`. Prepare one local JSON object for [the comparison code](relative.py). Use consistent lowercase term keys throughout. Keep the original receipts available for the preview.

| Field | Contents |
| --- | --- |
| `games` | Array with one row per literal Roblox search hit. Copy `term`, `universe`, `owner`, `ccu` and `url` from the relevant source. Record `reason`, boolean `meaningful` and `representative`, and `duplicate_group` when applicable. Keep excluded matches with reasons. |
| `social` | An object with `pages` keyed by the original numeric lookup step. Set `lead`, `platform`, `rows` returned and `active` in the study window. In `posts` give `page`, `term`, `platform`, public `url`, `creator`, `date`, `date_origin` (initial, supplemental or youtube), `status` (direct, uncertain or excluded) and `reason`. Include `date_step` for dates recovered from another provider search. Use `account_id` and `shared_owner` to reconcile repeated accounts. Count initial-date uses separately. For YouTube recovery retain the public date evidence and disclose that the date is reviewer supplied. The study uses the seven complete UTC dates preceding the earliest Roblox chart date. |
| `weekly` | Array of topic receipts from `weekly_topics.py` for the same pair of full weeks. Keep coverage problems visible. |


Submit validation observations only. No candidate list, pick, ranking override or summary is accepted here. The run’s weekly counts must reproduce the stored provider fields. Raw lookup rows, derived weekly volumes and manually labeled uses are different measurements. Keep unsearched platforms unknown and show competing interpretations. A decrease in social activity does not elevate any other candidate.

Check coverage, IDs, source links, ambiguous cases, ties and missing measurements before submitting. Every searched term needs an inventory entry. Omit unavailable observations and disclose the gap. Never substitute made-up rows.

```sh
python3 desk.py subject RUN --worker Coordinator --preview < validation.json
python3 desk.py subject RUN --worker Coordinator < validation.json
```

The first command is read-only. Submit once when the evidence and reasoning are accurate. The code can check consistency and recompute comparisons. Reviewers remain responsible for meaning, independence and the scope of their claims. Always give the comparison, even when a design choice remains uncertain.

The generated decision report is authoritative. `finish` replays the ranking and validation and fails on disagreement. Optional `--report` text is stored privately as analyst notes. The dashboard shows the generated result. When there is no unique subject, record the comparison without a game. Do not treat completed task counts as evidence checks.

### Apply the subject

- A design preference is a judgment about a playable action. Explain why the subject suits the framework, what other readings imply and what observation would reverse the choice. A high position by itself cannot justify calling a subject viral or forecasting earnings.
- At `apply`, keep the same subject in the opening frame, free action, visible result and proposal. Show the hook, tension, input, reward and next choice. Map the supported principles to those actions. If a suitable clip structure lacks performance data, say so. If no defensible playable connection exists, describe that gap without inventing a substitute.

## Choose one decision

At `fit`, storyboard the first minute twice from the same starting position. A different free choice must lead to a visibly different outcome on a phone even with the interface hidden. Describe the changed next move. Before a build this is a design sketch. After authorization verify it with ordinary solo play.

Try removing every added system. If two tool effects can deliver the promise, use `--note tool`. Keep the subject consistent throughout the test.

Only replace the tool choice if the observed clip depends on the proposed decision, the promised action fails without the replacement, and one scene, one gesture, two options and comparable build and upkeep effort still suffice. Provide the public example with `--source URL`. State in chat what removing the decision breaks and why the effort fits.

| Completion note | The one playable choice | Reject the exception when |
| --- | --- | --- |
| `tool` | Choose two different ways to progress, then try the selected tool. | Default whenever either exception is unproven. |
| `routing` | In a small tycoon, route limited output between two fixed slots. Save the choice. It must change later production. | The structure just shows a reward or the clip only needs a bigger number. |
| `counter` | In a compact RPG, save one of two powers. A visible change in one opponent's behavior must reverse which power works best. | A stronger tool always wins, or appeal depends on a familiar roster. |

Choose one. If the promise requires both substitutions or neither can fit, reject the subject. Recheck the principle mapping against the final choice. Keep the source for each exception in the tracker. Agents verify necessity and effort. No extra prototypes.

## One seven-day test

When recommending a prototype, return one original game, one feasible build scope, an explicit optional purchase and one clip that demonstrates the actual reward. Test one variable within the same game using randomized assignment where possible. Define the main metric, observation window, minimum useful effect and sample requirement before launch. Document assumptions if no baseline exists. Keep every other material condition comparable.

When feasible, compare a chosen tool with an equally useful assigned tool. Count a voluntary retry within a prespecified observation window per assigned eligible new player. Include early exits in the denominator. Justify the window from the intended loop duration or prior measurements. Keep offered tools comparable. Report uncertainty. Replay does not establish purchase demand.

Use organic TikTok only and no ads. Separate attributed starts per view, first payoff, voluntary repeat, eligible next-day return, paying players, earned Robux and actual development hours. Analyze new Recommended for You users separately from TikTok and other acquisition sources. Record when players exit relative to the first action, payoff and choice. After seven full days report denominators, uncertainty, missing attribution, idle time, exceptional spenders, build changes and earned Robux per development hour. Mark immature cohorts pending. Follow up only on request. Ask for explicit approval before recording any durable conclusion.
