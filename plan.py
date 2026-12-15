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
        task("trend.roblox", "Roblox context", "Check Top Trending and Up-and-Coming for emerging subjects. Keep earnings ranks fixed.", 65),
        task("trend.tiktok", "TikTok", "Check the subject in dated Roblox TikToks. Verify independent organic clips and comparable views.", 120),
        task("trend.youtube", "YouTube Shorts", "Check the subject in dated Roblox Shorts. Verify independent creators and comparable views.", 120),
        task("trend.instagram", "Instagram Reels", "Check the subject in dated Roblox Reels. Check creator baselines and cross-posts.", 120)]
    synthesis = [
        task("audit", "Check the 50 loops", "Audit source independence. Define each transferable principle, exclusions and a falsifiable test before counting.", 80),
        task("principles", "Check transferable principles", "Two separate readings per principle across all games. Count agreements, conflicts, unknowns and genre coverage.", 300),
        task("framework", "Scope the solo progression loop", "Show one phone action, a visible change to a saved project, a tool choice and an immediate retry. Keep the change in view.", 90),
        task("apply", "Apply the principles", "Map each supported principle to a decision and observable player behavior. Explain exclusions and scope limits.", 80),
        task("subject", "Check the trending subject", "Name the meme, event or challenge. Check momentum and uptake by independent Roblox creators. Report verified or unverified.", 90),
        task("format", "Verify the clip structure", "Compare creator baselines by platform. Show how the opening and payoff match real gameplay. Flag weak evidence separately.", 90),
        task("fit", "Test the player's choice", "Sketch two endings. Keep the tool unless the verified promise needs routing or a tactical counter at comparable effort. Select one.", 70)]
    brief = [
        task("proposal", "One original game", "Give one playable loop, the first reward, the next choice, a truthful clip, purchase hypothesis, effort and risks.", 70),
        task("evaluation", "Plan the seven-day test", "Separate TikTok from Home. Check early exits, replay, returns and earnings. Label days 8–28 as pending until mature.", 50),
        task("report", "Check and deliver the brief", "Report one recommendation, evidence strength, missing data, and one decision-changing experiment. Keep lessons provisional.", 45)]
    return [
        stage("charts", "Collect Top Earning", "Worldwide · All devices · Robux spent in the past seven days.", charts),
        stage("sample", "Validate the earnings list", "Check the data and compare against last week without reranking.", sample),
        stage("games", "Review gameplay evidence", f"Verify {count} games and review {count * 3} transcripts. Flag missing evidence.", games),
        stage("trends", "Collect topic and format evidence", "Check Roblox, TikTok, YouTube Shorts and Instagram Reels separately.", trends),
        stage("synthesis", "Test the principles", "Apply the evidence to active progression. Verify the subject and clip, then test which player decision they require.", synthesis),
        stage("brief", "Recommend one game", "One original prototype with a specific test and a clear reason to reconsider.", brief)]
