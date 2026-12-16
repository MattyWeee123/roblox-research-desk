"""Synthetic offline tests for anonymous discovery."""
from datetime import datetime, timezone
import json
from unittest import TestCase
from unittest.mock import patch

import viewlify

NOW = datetime(2026, 12, 15, 5, tzinfo=timezone.utc)
POST = dict(url="https://www.tiktok.com/@alice/video/123", handle="alice",
            publishedAt="2026-12-08T00:00:00Z", views=800, title=None)


def page(category, rows):
    obj = dict(category=category, showcase=True, videos=rows)
    return {"content":[{"type":"text","text":json.dumps(obj)}]}


class PreviewTests(TestCase):
    def test_public_calls_and_repeated_id(self):
        def respond(headers, method, params, number=None):
            self.assertNotIn("Authorization", headers)
            if method == "initialize":
                return dict(protocolVersion="2024-11-05")
            if method == "notifications/initialized":
                return
            self.assertEqual(method, "tools/call")
            self.assertEqual(params["name"], "get_trending")
            self.assertEqual(headers["MCP-Protocol-Version"], "2024-11-05")
            return page(params["arguments"].get("category"), [POST])
        with patch("viewlify._rpc", side_effect=respond) as rpc:
            result = viewlify.collect(NOW)
        self.assertEqual(rpc.call_count, 11)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["title"], "")
        self.assertEqual(result[0]["categories"], ["general","gaming","food","fitness","beauty",
                                                   "pets","comedy","sports","music"])

    def test_bad_dates_handles_and_urls(self):
        bad = [dict(POST, publishedAt=stamp) for stamp in ("2026-12-07T23:59:59Z",None,"invalid",
               "2026-12-15T00:00:00Z","2026-12-14T18:00:00-07:00","2026-12-14T10:00:00")]
        bad += [dict(POST, handle="different"), dict(POST, views=True),
                dict(POST, url="https://www.tiktok.com/@alice/photo/123")]
        self.assertEqual(viewlify._normalize(NOW, [(None,x) for x in bad],"preview"), [])
        good = dict(POST,publishedAt="2026-12-15T00:05:00+01:00")
        self.assertEqual(viewlify._normalize(NOW, [(None,good)],"preview")[0]["date"],"2026-12-14")

    def test_rate_limit_stops_without_retry(self):
        with patch("viewlify.http.client.HTTPSConnection") as conn:
            conn.return_value.getresponse.return_value.status = 429
            with self.assertRaisesRegex(ValueError,"rate limit"):
                viewlify.collect(NOW)
            conn.assert_called_once()
            conn.return_value.close.assert_called_once()

    def test_category_fallback_is_a_failure(self):
        with patch("viewlify._rpc", side_effect=[dict(protocolVersion="2024-11-05"),None,
                   page(None,[POST]),page(None,[POST])]) as rpc:
            with self.assertRaisesRegex(ValueError,"category"):
                viewlify.collect(NOW)
            self.assertEqual(rpc.call_count,4)

    def test_replay_discards_nontrending_calls(self):
        row = dict(source=POST["url"],caption_hint="Prompt",views_snapshot="800",
                   post_date_utc="2026-12-08",call_ids="3 5 6 18")
        other = dict(row,source=POST["url"]+"0",call_ids="1 2 4 11 12 15 16 17 18")
        with patch("viewlify._rpc",side_effect=AssertionError):
            rows = viewlify.replay(NOW,[row, row, other])
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]["categories"],["gaming","general","food"])
        self.assertEqual(rows[0]["title_basis"],"caption_hint")
        self.assertEqual(rows[0]["views"],800)
