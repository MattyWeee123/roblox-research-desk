"""No network required."""
import json
from unittest import TestCase
from unittest.mock import patch

from public_feed import fetch, leads


class PublicFeedTests(TestCase):
    def test_platforms_are_distinct_and_always_provisional(self):
        result = leads([
            dict(platform="tiktok", contentType="Photo", postLink="https://www.tiktok.com/@abc/video/1"),
            dict(platform="instagram", contentType="Video", postLink="https://www.instagram.com/p/xyz/"),
            dict(platform="youtube", contentType="Short", postLink="https://youtube.com/shorts/abc123ABC12",
                 title="Roblox game"),
        ])
        self.assertEqual(result["status"], "discovery_only")
        self.assertIn("no_video_leads", result["tiktok"]["flags"])
        self.assertIn("no_roblox_title_match", result["instagram"]["flags"])
        self.assertIn("short_form_unverified", result["instagram"]["flags"])
        self.assertIn("dates_unverified", result["youtube"]["flags"])
        self.assertTrue(result["youtube"]["leads"][0]["roblox_in_title"])

    def test_drops_unsafe_links_and_duplicates(self):
        valid = "https://www.tiktok.com/@example/video/123"
        urls = [valid, valid + "?tracking=extra", valid + "/other", "http://tiktok.com/@x/video/1",
                "https://tiktok.com.evil.example/@x/video/2", "https://instagram.com/reel/3"]
        result = leads([dict(platform="tiktok", contentType="Video", postLink=url) for url in urls])
        self.assertEqual(result["tiktok"]["leads"], [{"url": valid, "roblox_in_title": False}])

    @patch("public_feed.http.client.HTTPSConnection")
    def test_fixed_free_endpoint_and_no_redirects(self, connection):
        conn = connection.return_value
        reply = conn.getresponse.return_value
        reply.status = 302
        with self.assertRaises(ValueError):
            fetch()
        conn.request.assert_called_once_with("GET", "/api/v1/trending")
        reply.read.assert_not_called()
        reply.status = 200
        reply.read.return_value = json.dumps({"outliers": []}).encode()
        self.assertEqual(fetch(), [])
