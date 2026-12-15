"""Free discovery leads only. https://viraloutliers.com/docs/skills/api/trending-viral-posts"""
import http.client
import json
import re

PATHS = {
    "tiktok": r"/@[a-zA-Z0-9_.]+/video/[0-9]+",
    "instagram": r"/(?:reels?|p)/[a-zA-Z0-9_-]+",
    "youtube": r"/shorts/[a-zA-Z0-9_-]{11}",
}


def fetch():
    # A single fixed, anonymous HTTPS request. No redirects, cookies or API keys.
    conn = http.client.HTTPSConnection("viraloutliers.com", timeout=15)
    try:
        conn.request("GET", "/api/v1/trending")
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError("Feed unavailable")
        return json.loads(response.read(1_000_000))["outliers"]
    finally:
        conn.close()


def leads(rows):
    if not isinstance(rows, list):
        raise ValueError("Expected outliers list")
    found = {platform: [] for platform in PATHS}
    seen = set()
    for row in rows:
        platform = row.get("platform")
        if platform not in PATHS or row.get("contentType") != ("Short" if platform == "youtube" else "Video"):
            continue
        raw = str(row.get("postLink", "")).split("?")[0].split("#")[0].rstrip("/")
        match = re.fullmatch(r"https://(?:www\.)?" + platform + r"\.com(" + PATHS[platform] + ")", raw)
        if not match:
            continue
        path = match.group(1)
        ident = (platform, path.split("/")[-1])
        if ident in seen:
            continue
        seen.add(ident)
        found[platform].append(dict(url=f"https://www.{platform}.com{path}",
                                    roblox_in_title="roblox" in str(row.get("title") or "").lower()))
    result = dict(source="Viral Outliers", status="discovery_only", feed_posts=len(rows),
                  warning="Unfiltered teaser. Verify dates, topic, format, originality and paid status separately.")
    for platform, items in found.items():
        flags = ["dates_unverified", "short_form_unverified"]
        if not items:
            flags.append("no_video_leads")
        if not any(v["roblox_in_title"] for v in items):
            flags.append("no_roblox_title_match")
        result[platform] = dict(flags=flags, leads=items)
    return result


def main():
    try:
        print(json.dumps(leads(fetch())))
        return 0
    except (ValueError, OSError, http.client.HTTPException, TypeError, KeyError, AttributeError):
        print(json.dumps({"status": "unavailable", "source": "Viral Outliers"}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
