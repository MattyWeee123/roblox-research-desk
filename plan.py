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
                          "Summarize action, reward, next choice and reason to return in 35 words or fewer. Flag gaps.", 30))
    trends = [
        task("trend.roblox", "Roblox momentum", "Use Top Trending and Up-and-Coming for format ideas. Check historical popularity separately.", 50),
        task("trend.tiktok", "TikTok formats", "Check public examples from the past seven days and compare similar clips.", 110),
        task("trend.youtube", "YouTube formats", "Look for independent recent examples of an opening, tension and payoff.", 100)]
    synthesis = [
        task("audit", "Check the evidence", "Deduplicate reposts and creators. Qualify weak comparisons and conflicting advice.", 60),
        task("patterns", "Rank two or three mechanics", "Count each game once per mechanic. Include counterexamples and an inexpensive test.", 80),
        task("ideas", "Generate more than five concepts", "Vary actions, progression, social play and organic clip formats. Combine compatible mechanics.", 110),
        task("rank", "Select five distinct hypotheses", "Compare every idea on the same criteria. Merge similar games before ranking.", 65)]
    brief = [
        task(f"idea.{n}", f"Game proposal {n}", "Specify a promise, playable loop, effort, optional purchase, truthful clip and a falsifiable prediction.", 45)
        for n in range(1, 6)]
    brief.extend([
        task("evaluation", "Plan the seven-day evaluation", "Define exposure and player minimums. Separate TikTok reach, replay and earnings. No paid ads.", 50),
        task("report", "Check and deliver the brief", "Verify sources and coverage. Keep lessons provisional until explicitly approved.", 45)])
    return [
        stage("charts", "Collect Top Earning", "Worldwide · All devices · Robux spent in the past seven days.", charts),
        stage("sample", "Validate the earnings list", "Check the data and compare against last week without reranking.", sample),
        stage("games", "Review gameplay evidence", f"Verify {count} games and review {count * 3} transcripts. Flag missing evidence.", games),
        stage("trends", "Check emerging formats", "Compare recent Roblox, TikTok and YouTube signals.", trends),
        stage("synthesis", "Compare mechanics and ideas", "Weigh the evidence and narrow a wider pool to five distinct tests.", synthesis),
        stage("brief", "Prepare five proposals", "Describe the smallest playable versions and how to evaluate them.", brief)]
