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

## Choose a framework and apply the evidence

Use current [Roblox Discovery](https://create.roblox.com/docs/discovery), [monetization measures](https://create.roblox.com/docs/production/analytics/monetization) and applicable policies. State which claims are platform facts, which are external correlations, and which are assumptions. Do not default to idle time, paid randomness or a particular genre. Keep any unapproved framework a working hypothesis. Recheck [paid random item rules](https://create.roblox.com/docs/production/monetization/paid-random-items) before considering chance purchases.

For the single framework under consideration, check first-session clarity on a phone, meaningful replay, persistence, low-concurrency viability, optional purchase value, creator effort and the ongoing content burden. Show supporting facts, risks and missing information. Exclude approaches relying on manipulated engagement, misleading presentation or unavailable distribution. Where the evidence cannot choose implementation details, prefer the least expensive reversible test of the main uncertainty. Estimate build and maintenance hours separately. Avoid a weighted score or a made-up probability of success.

Map each supported principle to a player decision in that one loop, an observable event and a result that would count against it. Explain incompatible or narrowly scoped principles. Keep the design original. Never assemble a set of hybrid games.

## Find a presentation that shows the real loop

Gather evidence separately. Fit the format only after defining the loop. A format is the opening, tension and payoff someone can see in actual play. A tag, trending sound or chart overlap alone cannot establish it.

1. Use `python3 screen.py --context trending` and `--context new` for separate Roblox follow-up lists. Consider emerging presentations beyond the earnings overlap. Check examples directly. A Popular snapshot alone cannot show longevity.
2. Use `python3 public_feed.py` for the free [Viral Outliers public sample](https://viraloutliers.com/docs/skills/api/trending-viral-posts). It is a small mixed feed. Verify links, dates, format, sponsorship and relevance independently. Check accessible [TikTok Creative Center](https://ads.tiktok.com/resources/help/article/how-to-use-trends) results and public vendor examples. Treat login barriers as gaps. Aggregate audience estimates from [TikTok One](https://ads.tiktok.com/help/article/about-custom-insights-in-tiktok-one?lang=en) cannot identify who viewed a particular post.
3. Preview `python3 social.py --formats` offline. Use `python3 social.py --input FILE --formats` with authorized exports keyed by tiktok, youtube, instagram and formats, or `--input FILE --platform tiktok` for a single search response. Only with an approved budget and VIRLO_API_KEY, use `python3 social.py --live --formats`. Never print keys. No retries or further paid pages without authorization.
4. [Virlo search](https://dev.virlo.ai/docs/search) covers a rolling seven days. The initial plan requests one 25-result page per platform, sorted by rising views, and one global [format list](https://dev.virlo.ai/docs/content-trends). At the documented rates that costs up to $0.40 in metered credits. Top-up terms are separate. Disclose returned counts, missing pages, scope and filter relaxation. The format list refreshes hourly. Median discovery lag is about four days. Compare weekly creator counts against the provider's previous comparable week. Recent partial days are incomplete.
5. Identify recurring opening → tension → payoff across independent creators. Check the short-form URL and actual clip. Deduplicate reposts, cross-posts, shared scripts and creator aliases. Separate boosts, giveaways and sponsored clips. Give each creator one vote within each platform. Record actual observation age, date, platform, region when known and source links.
6. Compare each relevant clip's views with the median of that creator's similar-length, same-platform organic clips at the same elapsed age. Include misses. Report numerator, baseline, sample size, and creator-level ratios separately by platform. If age-matched snapshots or a positive baseline are unavailable, leave lift unknown. Do not pool raw views across services. Report aggregate audiences with provenance, never infer individual ages.
7. Prefer formats with increasing independent creator participation and repeated above-baseline performance from independent relevant creators. This is a provisional filter, never a forecast. If the evidence is weak, deliver one honest clip hypothesis marked **unverified**. A successful video still needs attributed starts and voluntary repeats to establish game fit.

## One seven-day test

Return one original game, one feasible build scope, an explicit optional purchase and one clip that demonstrates the actual reward. Test one variable within the same game using randomized assignment where possible. Define the main metric, observation window, minimum useful effect and sample requirement before launch. Document assumptions if no baseline exists. Keep every other material condition comparable.

Organic TikTok only. No ads. Separate attributed starts per 1,000 views, first payoff, voluntary repeat, eligible next-day return, paying players, earned Robux and actual development hours. Analyze Roblox Home traffic separately. After seven full days, report denominators, uncertainty, missing attribution, idle activity, exceptional spenders and build changes. A small or immature sample is inconclusive. Earned Robux per development hour is an observed outcome, not a pre-launch prediction. Request approval before recording any durable conclusion.
