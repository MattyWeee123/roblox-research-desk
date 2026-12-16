"""Workflow definitions. Time budgets are projections in seconds of active work."""
from screen import SIZE


def task(key, title, description, seconds, source=None):
    return dict(id=key, title=title, description=description, estimate=seconds,
                source=source, status="pending", started=None, updated=None,
                finished=None, worker=None, note=None, error=None, recovery=None)


def stage(key, title, description, tasks):
    return dict(id=key, title=title, description=description, tasks=tasks)


def plan(queue=None):
    charts = [task("chart.all.E", "Top Earning · All devices",
                   "Read ranks 1–50 worldwide, all ages and devices. Validate the chart filters.", 3,
                   "https://www.roblox.com/charts?country=all&device=all&sortId=top-earning")]
    sample = [
        task("validate", "Validate the snapshot",
             "Confirm 50 distinct universe IDs from the current worldwide earnings list.", 2),
        task("compare", "Compare with last week",
             "Match universe IDs against seven days earlier. Flag missing history.", 3),
        task("shortlist", "Keep ranks 1–50",
             "Keep every Top Earning game in the published order.", 2)]
    games = []
    count = len(queue) if queue is not None else SIZE
    for n in range(1, count + 1):
        game = queue[n - 1] if queue else {}
        name = game.get('game', f"Game {n}")
        role = game.get('role', 'Reference')
        games.append(task(f"g{n}.verify", f"{name} · Identity",
                          f"{role}. Verify the creator, place, recent updates and relevant videos.",
                          40, game.get('url')))
        for i, angle in enumerate(("new-player experience", "progression and rewards",
                                   "experienced play or criticism"), 1):
            games.append(task(f"g{n}.v{i}", f"{name} · Video {i}",
                              f"Seek an independent perspective on {angle}. Read captions and link the relevant moment.", 90))
        games.append(task(f"g{n}.note", f"{name} · Core loop",
                          "Trace action, feedback, retained change and next decision. Name a general design principle, scope and competing explanation in the working notes.", 30))
    trends = [
        task("trend.scan", "Roblox charts and emotes", "Read worldwide charts and game descriptions. Compare phrases with weekly Marketplace emote names, keeping repeated game titles separately.", 240),
        task("trend.search", "Check the wording in games", "Search each candidate on Roblox. Count distinct owners and show the exact text. Exclude tag stuffing and unrelated uses from interpretation.", 60),
        task("trend.activity", "Check player history", "Check Statroblox history and two full weeks of CCUCheck hourly means. Keep game activity and social growth separate. Mark gaps unknown.", 30),
        task("trend.topics", "Check Roblox leads on short video", "Freeze Roblox ranks with desk.py rank. Validate the leaders on TikTok, Instagram Reels and YouTube Shorts. Distinguish spoken or visible references from caption matches.", 100),
        task("trend.formats", "Separate marketing formats", "Identify recurring structures in the same short videos. Record what changes between examples.", 140),
        task("trend.tiktok", "TikTok", "Check specific references, original posts, spoken language and creator communities.", 120),
        task("trend.instagram", "Instagram Reels", "Verify the subject in Reels, including caption and visual context. Flag cross-posts.", 120),
        task("trend.youtube", "YouTube Shorts", "Check original Shorts for the same reference in different contexts. Verify the Shorts link, date and creator. Exclude reposts.", 120)]
    synthesis = [
        task("audit", "Check the 50 loops", "Audit source independence. Define each transferable principle, exclusions and a falsifiable test before counting.", 80),
        task("principles", "Check transferable principles", "Two separate readings per principle across all games. Count agreements, conflicts, unknowns and genre coverage.", 300),
        task("framework", "Scope the solo progression loop", "Show one phone action, a visible change to a saved project, a tool choice and an immediate retry. Keep the change in view.", 90),
        task("format", "Verify the clip structure", "Check creator growth and performance of Roblox clips on TikTok, Reels or Shorts. Explain the hook, player input and visible payoff.", 90),
        task("subject", "Validate the frozen Roblox ranking", "Recompute the entire Roblox order and compare with the frozen one. Report independent Roblox adoption, matched social samples and week-over-week activity separately. Preserve ties and gaps.", 90),
        task("apply", "Make the subject playable", "Use the single Roblox leader and explain uncertainty. Map the format to the opening frame, player action and saved payoff. Apply the supported principles.", 95),
        task("fit", "Test the player's choice", "Sketch two endings. Keep the tool unless the proposed loop needs routing or a tactical counter at comparable effort. Select one.", 70)]
    brief = [
        task("proposal", "One original game", "Give one playable loop, the first reward, the next choice, a truthful clip, purchase hypothesis, effort and risks.", 70),
        task("evaluation", "Plan the seven-day test", "Separate TikTok from Home. Check early exits, replay, returns and earnings. Label days 8–28 as pending until mature.", 50),
        task("report", "Deliver the research decision", "Give the relative order, coverage, gaps, one prototype hypothesis and a way to test it.", 45)]
    return [
        stage("charts", "Collect Top Earning", "Worldwide · All devices · Robux spent in the past seven days.", charts),
        stage("sample", "Validate the earnings list", "Check the data and compare against last week without reranking.", sample),
        stage("games", "Review gameplay evidence", f"Verify {count} games and review {count * 3} transcripts. Flag missing evidence.", games),
        stage("trends", "Find cultural trends", "Start with Roblox charts and emotes. Check player history, then verify references across three short-video platforms.", trends),
        stage("synthesis", "Test the principles, format and subject", "Compare all observed subjects and explain the trade-offs for a prototype.", synthesis),
        stage("brief", "Report the decision", "Recommend one original prototype and report the limits of the comparison.", brief)]
