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
        task("trend.formats", "Discover repeatable formats", "Start with Virlo Content Trends. Check the recipe, creator growth and examples. Shortlist formats a player can perform on a phone.", 140),
        task("trend.topics", "Today's topics", "Check the daily list for an optional theme. A missing topic does not rule out a format.", 45),
        task("trend.roblox", "Roblox context", "Check Top Trending and Up-and-Coming for emerging subjects. Keep earnings ranks fixed.", 65),
        task("trend.tiktok", "TikTok", "Check the format in dated organic Roblox TikToks, including misses. Compare each creator's usual views.", 120),
        task("trend.youtube", "YouTube Shorts", "Verify the same format in actual Roblox Shorts. Check independence, age and creator baselines.", 120),
        task("trend.instagram", "Instagram Reels", "Check Roblox Reels against the format and each creator's baseline. Exclude cross-posts.", 120)]
    synthesis = [
        task("audit", "Check the 50 loops", "Audit source independence. Define each transferable principle, exclusions and a falsifiable test before counting.", 80),
        task("principles", "Check transferable principles", "Two separate readings per principle across all games. Count agreements, conflicts, unknowns and genre coverage.", 300),
        task("framework", "Scope the solo progression loop", "Show one phone action, a visible change to a saved project, a tool choice and an immediate retry. Keep the change in view.", 90),
        task("format", "Verify the clip structure", "Compare creator growth and Roblox performance. Explain the hook, real player input, visible payoff and what can change.", 90),
        task("subject", "Check the optional topic", "Verify current Roblox adoption separately. Keep the format if the topic fails.", 60),
        task("apply", "Turn the format into play", "Map the hook to the first frame, the tension to a player action and the payoff to a saved change. Apply the supported principles.", 95),
        task("fit", "Test the player's choice", "Sketch two endings. Keep the tool unless the verified promise needs routing or a tactical counter at comparable effort. Select one.", 70)]
    brief = [
        task("proposal", "One original game", "Give one playable loop, the first reward, the next choice, a truthful clip, purchase hypothesis, effort and risks.", 70),
        task("evaluation", "Plan the seven-day test", "Separate TikTok from Home. Check early exits, replay, returns and earnings. Label days 8–28 as pending until mature.", 50),
        task("report", "Check and deliver the brief", "Report one recommendation, evidence strength, missing data, and one decision-changing experiment. Keep lessons provisional.", 45)]
    return [
        stage("charts", "Collect Top Earning", "Worldwide · All devices · Robux spent in the past seven days.", charts),
        stage("sample", "Validate the earnings list", "Check the data and compare against last week without reranking.", sample),
        stage("games", "Review gameplay evidence", f"Verify {count} games and review {count * 3} transcripts. Flag missing evidence.", games),
        stage("trends", "Find viral formats", "Find repeatable clips, then check Roblox adoption on TikTok, YouTube Shorts and Instagram Reels.", trends),
        stage("synthesis", "Test the principles and format", "Confirm what players can recreate, then design the game around that moment.", synthesis),
        stage("brief", "Recommend one game", "One original prototype with a specific test and a clear reason to reconsider.", brief)]
