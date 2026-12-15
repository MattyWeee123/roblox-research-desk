# From earnings evidence to one prototype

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

The slots 1–3 correspond to the game's three video tasks. Use total minutes and seconds. The checker validates the queue, slots and labels, builds links and counts each game once. It checks exact caption starts against temporary browser exports when present. Review any reviewer-supplied times manually when no local export exists. Humans or agents verify the actual passages, independence of recordings and accuracy of labels. No text classifier can establish the causal effect. Only the operational checkpoint is saved by this command.

- Report agreement on support, contrary, unknown and disputed ranks separately, each out of 50. Positive agreement is twice the shared positives divided by both reviewers' total positives. It is undefined if neither saw any support.
- A single genre limits the scope. For broader transfer, look for independent examples in more than one genre, and repeat the count without the largest supporting genre. Flag dependence on one creator or franchise. Look for a successful game that accomplishes the same goal differently.
- These are descriptive checks. Two readers of the same clips share the same selection bias. Treat the result as a hypothesis until matched comparison data or a controlled test exists. A broad claim needs stronger evidence than mere frequency.

## Apply the fixed framework

Use one **active progression tycoon that works solo** every week. This is a design constraint. Keep it fixed unless the user changes it. New player data can inform pacing, controls, purchase value and presentation within the game. Never retrain a score, infer a new genre or save a lesson automatically.

- Start with one phone-friendly action on a small plot, even with an empty server. Show the earned result on the plot within the first minute. Let the player choose an upgrade by minute three that changes what they can do on their next attempt. These are design targets, never Roblox thresholds.
- Save the visible change, show the next project and let the player resume it later. A friend can help with that project at any time. Keep the whole loop available alone. Avoid rewards that require staying connected while idle.
- Offer an optional, clearly priced cosmetic after the player experiences the value. Keep the initial design free of paid random rewards. Estimate build and upkeep hours separately.
- For each supported principle, give a player decision, observable event and counterexample. Explain omissions or conflicts. Make the game original. Check [Discovery](https://create.roblox.com/docs/discovery), the [FAQ](https://create.roblox.com/docs/discovery-faq) and applicable policies for changes. Raise any conflict with the user.

## Check the subject before the clip

Research in parallel with the game reviews. Keep three questions separate. What is spreading? Is it reaching Roblox creators? What opening, tension and payoff can we demonstrate in our actual game?

1. **Collect subjects without a genre filter.** Run `python3 public_feed.py` for free [Viral Outliers](https://viraloutliers.com/docs/skills/api/trending-viral-posts) leads. Check [TikTok Creative Center](https://ads.tiktok.com/resources/help/article/how-to-use-trends) and available public vendor examples. Use `python3 screen.py --context trending` and `--context new` for Roblox context. Neither list affects the 50 earnings ranks.
2. **Look for a named event, meme or challenge.** [Virlo Topic Trends](https://dev.virlo.ai/docs/topic-trends) supplies broad regional lists. Track first detection, latest momentum check, dated examples and whether the topic is still rising. Check related names, recurring stories, stale estimates, missing days and duplicates. Exemplar views alone cannot explain why a clip spread.
3. **Verify Roblox relevance.** Search for Roblox and the same subject together on TikTok, Shorts and Reels separately. Check actual clips, dates, creators, geographic coverage, paid status, filter relaxation and missing pages. Exclude cross-posts, reposts, shared scripts, giveaways and boosts. Deduplicate creator aliases. Show one observation per independent creator per platform. Never infer individual ages from a trend.
4. **Complete `subject`.** Use `--note verified --source URL` only with dated rising activity and corroborating organic Roblox clips from at least two independent creators. State which platforms showed uptake and link both examples in chat. This minimum is an operational check. It establishes neither broad audience demand nor causation. Otherwise use `--note unverified`, disclose gaps and label any proposed theme speculative.
5. **Complete `format` independently.** Compare each clip's views to the median of similar-length organic clips from the same creator, platform and elapsed age. Include misses, counts, baseline, observation time and ratios. Leave lift unknown without a positive age-matched baseline. Never pool raw views across services. Look for growing creator participation and repeated above-baseline results. Use [Virlo Content Trends](https://dev.virlo.ai/docs/content-trends) only as a separate format lead. Verify the structure from actual clips. Mark weak evidence unverified even for an established subject. Use the same verified/source or unverified command options as for the subject. Keep a single truthful gameplay clip hypothesis when evidence is sparse.

### Virlo access

Default commands only print requests and cost estimates. Append `--input FILE` for authorized offline JSON. Only an approved budget and VIRLO_API_KEY permit `--live`. Never print keys, open accounts, retry paid calls or fetch additional pages without authorization.

| Command | Authorized input | Planned metered cost if live |
| --- | --- | ---: |
| `python3 topic_trends.py` | Seven global daily lists in two date-range responses, 4 + 3 days. A JSON array or one response works. | $0.50 |
| `python3 topic_trends.py --today` | Latest daily response instead of the weekly scan | $0.25 |
| `python3 topic_trends.py --check 'named subject'` | [Search](https://dev.virlo.ai/docs/search) responses keyed by tiktok, youtube and instagram. One page of up to 25 clips per platform for one subject. | Up to $0.15 |
| `python3 social.py --formats` | Optional separate bundle with three broad Roblox searches and a global formats response keyed by formats | Up to $0.40 extra |

A week plus one subject check costs up to $0.65 in usage at the documented rates. Top-up terms are separate. Report actual coverage. A dry run, an empty page or a source we could not access supplies no positive evidence.

## One seven-day test

Return one original game, one feasible build scope, an explicit optional purchase and one clip that demonstrates the actual reward. Test one variable within the same game using randomized assignment where possible. Define the main metric, observation window, minimum useful effect and sample requirement before launch. Document assumptions if no baseline exists. Keep every other material condition comparable.

Organic TikTok only. No ads. Separate attributed starts per 1,000 views, first payoff, voluntary repeat, eligible next-day return, paying players, earned Robux and actual development hours. Analyze new Recommended for You users separately from TikTok and all other acquisition sources. Track first-play exits under 60 seconds and at 61–180 seconds. After seven full days, report denominators, uncertainty, missing attribution, idle activity, exceptional spenders and build changes. A small or immature sample is inconclusive. Measure earned Robux per development hour after launch. Seven days gives an early read. Label days 8–28 pending and check later retention only when those cohorts mature. Request approval before recording any durable conclusion.
