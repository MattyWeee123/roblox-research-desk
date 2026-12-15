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
        task("trend.roblox", "Roblox context", "Check Trending and Up-and-Coming for presentation. Keep the earnings list fixed.", 65),
        task("trend.tiktok", "TikTok", "Check dated organic TikTok examples and audience data availability. Link evidence or record the gap.", 120),
        task("trend.youtube", "YouTube Shorts", "Verify actual Shorts, dates, distinct creators and comparable viewer counts.", 120),
        task("trend.instagram", "Instagram Reels", "Verify actual Reels, dates, independent creators and reposts.", 120)]
    synthesis = [
        task("audit", "Check the 50 loops", "Audit source independence. Define each transferable principle, exclusions and a falsifiable test before counting.", 80),
        task("principles", "Check transferable principles", "Two separate readings per principle across all games. Count agreements, conflicts, unknowns and genre coverage.", 300),
        task("framework", "Evaluate one framework", "State the evidence for a feasible design, what could explain it instead, and its cheapest test. Flag unresolved choices.", 90),
        task("apply", "Apply the principles", "Map each supported principle to a decision and observable player behavior. Explain exclusions and scope limits.", 80),
        task("format", "Verify one presentation", "Compare creator baselines on each platform and check whether a real gameplay moment fits. Flag unvalidated formats.", 90)]
    brief = [
        task("proposal", "One original game", "Give one playable loop, the first reward, the next choice, a truthful clip, purchase hypothesis, effort and risks.", 70),
        task("evaluation", "Plan the seven-day test", "Predefine the primary comparison. Separate organic TikTok reach, active replay, returns, revenue and development effort.", 50),
        task("report", "Check and deliver the brief", "Report one recommendation, evidence strength, missing data, and one decision-changing experiment. Keep lessons provisional.", 45)]
    return [
        stage("charts", "Collect Top Earning", "Worldwide · All devices · Robux spent in the past seven days.", charts),
        stage("sample", "Validate the earnings list", "Check the data and compare against last week without reranking.", sample),
        stage("games", "Review gameplay evidence", f"Verify {count} games and review {count * 3} transcripts. Flag missing evidence.", games),
        stage("trends", "Collect format evidence", "Check Roblox, TikTok, YouTube Shorts and Instagram Reels separately.", trends),
        stage("synthesis", "Test the principles", "Check independent evidence, apply it to one framework, then select a presentation.", synthesis),
        stage("brief", "Recommend one game", "One original prototype with a specific test and a clear reason to reconsider.", brief)]
