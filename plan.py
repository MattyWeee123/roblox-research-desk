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
        task("trend.topics", "Find rising subjects", "Check the daily topic list and public sources for fresh growth. Screen the subject independently of the format.", 100),
        task("trend.roblox", "Roblox context", "Check Top Trending and Up-and-Coming for emerging subjects. Keep earnings ranks fixed.", 65),
        task("trend.tiktok", "TikTok", "Look for the subject in organic Roblox videos and photo posts. Test the video format and creator baselines separately.", 120),
        task("trend.youtube", "YouTube Shorts", "Check Roblox use of the subject and the format separately. Verify dates, independence and baselines.", 120),
        task("trend.instagram", "Instagram Reels", "Check the subject and clip structure in Roblox posts. Compare creator baselines and exclude cross-posts.", 120)]
    synthesis = [
        task("audit", "Check the 50 loops", "Audit source independence. Define each transferable principle, exclusions and a falsifiable test before counting.", 80),
        task("principles", "Check transferable principles", "Two separate readings per principle across all games. Count agreements, conflicts, unknowns and genre coverage.", 300),
        task("framework", "Scope the solo progression loop", "Show one phone action, a visible change to a saved project, a tool choice and an immediate retry. Keep the change in view.", 90),
        task("format", "Verify the clip structure", "Compare creator growth and Roblox performance. Explain the hook, real player input, visible payoff and what can change.", 90),
        task("subject", "Verify the required subject", "Require current growth and two independent Roblox creators using this subject within seven days. Otherwise withhold the game.", 90),
        task("apply", "Make the subject playable", "Keep the verified subject. Map the format to the opening frame, player action and saved payoff. Apply the supported principles.", 95),
        task("fit", "Test the player's choice", "Sketch two endings. Keep the tool unless the verified promise needs routing or a tactical counter at comparable effort. Select one.", 70)]
    brief = [
        task("proposal", "One original game", "Give one playable loop, the first reward, the next choice, a truthful clip, purchase hypothesis, effort and risks.", 70),
        task("evaluation", "Plan the seven-day test", "Separate TikTok from Home. Check early exits, replay, returns and earnings. Label days 8–28 as pending until mature.", 50),
        task("report", "Deliver the research decision", "Report a game and an experiment if the subject qualifies. Otherwise explain the evidence gap and withhold the recommendation.", 45)]
    return [
        stage("charts", "Collect Top Earning", "Worldwide · All devices · Robux spent in the past seven days.", charts),
        stage("sample", "Validate the earnings list", "Check the data and compare against last week without reranking.", sample),
        stage("games", "Review gameplay evidence", f"Verify {count} games and review {count * 3} transcripts. Flag missing evidence.", games),
        stage("trends", "Find viral subjects and formats", "Discover what is spreading and how creators present it. Verify Roblox adoption on three platforms.", trends),
        stage("synthesis", "Test the principles, format and subject", "Check the viral subject before applying the principles to a prototype.", synthesis),
        stage("brief", "Report the decision", "Recommend one original prototype or report why no subject qualified.", brief)]
