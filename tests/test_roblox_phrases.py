"""Offline checks for the on-demand Roblox phrase collector."""
import io
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

import roblox_phrases as rp


def listing(uid, name="Moon dance", paid=False):
    return dict(universeId=uid, rootPlaceId=uid + 100, name=name, isSponsored=paid)


def detail(uid, name="Moon dance", description=None, owner=42):
    return dict(id=uid, rootPlaceId=uid + 100, name=name, description=description,
                creator=dict(type="Group", name="Studio", id=owner), playing=uid, visits=1200)


def chart(rows, **changes):
    data = dict(games=rows, appliedFilters="country=all,device=all,age=all",
                sortId="top-trending", topicLayoutData=dict(infoText="Weekly change"))
    data.update(changes)
    return data


def record(rows, slug="top-trending"):
    return dict(slug=slug, filters="country=all,device=all,age=all", observed="2026-01-01T00:00:00Z",
                games=rows, description="Definition")


def metadata(rows):
    return [dict(at="2026-01-01T00:01:00Z", rows=rows)]


def feed(*rows):
    return dict(searchResults=[dict(contentGroupType="Game", contents=list(rows)),
                               dict(contentGroupType="User", contents=[listing(99)])])


class CollectorTests(TestCase):
    @patch.object(rp.time, "sleep")
    @patch.object(rp, "CHARTS", ["top-trending"])
    def test_pages_are_keyword_free_and_preserve_original_ranks(self, sleep):
        first = chart([listing(2)], nextPageToken="next+page")
        second = chart([listing(1)])
        with patch.object(rp, "get", side_effect=[first, second]) as get:
            result, sources = rp.index(rp.charts())
        self.assertEqual(sources[0]["count"], 2)
        self.assertEqual(result["1"]["ranks"]["top-trending"], 2)
        a, b = [parse_qs(urlsplit(call.args[0]).query) for call in get.call_args_list]
        self.assertEqual(set(a), {"country", "device", "sortId", "sessionId"})
        self.assertEqual(b, dict(a, pageToken=["next+page"]))

    @patch.object(rp.time, "sleep")
    @patch.object(rp, "CHARTS", ["top-trending"])
    def test_reject_incomplete_charts(self, sleep):
        bad = [chart([]), chart([listing(1, paid=True)]), chart([listing(1), listing(1)]),
               chart([listing(1)], sortId="up-and-coming"),
               chart([listing(1)], appliedFilters="country=us,device=all,age=all")]
        for page in bad:
            with self.subTest(page=page), patch.object(rp, "get", return_value=page), self.assertRaises(ValueError):
                rp.charts()
        cycle = [chart([listing(uid)], nextPageToken="same") for uid in [1, 2]]
        with patch.object(rp, "get", side_effect=cycle), self.assertRaisesRegex(ValueError, "loop"):
            rp.charts()

    def test_overlap_of_global_lists_is_one_game(self):
        a = record([listing(1)])
        b = record([listing(1)], "up-and-coming")
        b.update(filters=None, subtitle="Results for all devices and locations")
        games, receipts = rp.index([a, b])
        self.assertEqual(len(games), 1)
        self.assertEqual(len(receipts), 2)
        self.assertEqual(games["1"]["ranks"], {"up-and-coming": 1, "top-trending": 1})
        b["games"][0]["rootPlaceId"] = 7
        with self.assertRaises(ValueError):
            rp.index([a, b])
        with self.assertRaises(ValueError):
            rp.join(metadata([detail(1), detail(1)]), games)
        with self.assertRaises(ValueError):
            rp.join([], games)
        with self.assertRaises(ValueError):
            rp.join(metadata([dict(detail(1), rootPlaceId=888)]), games)

    @patch.object(rp.time, "sleep")
    def test_marketplace_duplicates_preserve_positions_only(self, sleep):
        emote = dict(id=23, assetType=61, name="Moon Dance!")
        pages = [dict(data=[emote], nextPageCursor="A+B"), dict(data=[emote], nextPageCursor="C")]
        with patch.object(rp, "get", side_effect=pages) as get:
            market = rp.emotes(2)
        self.assertTrue(market["hasMore"])
        self.assertEqual([i["position"] for i in market["items"]], [1, 2])
        self.assertEqual(get.call_args_list[0].args[0], rp.CATALOG)
        self.assertEqual(get.call_args_list[1].args[0], rp.CATALOG + "&Cursor=A%2BB")
        result = rp.compare(dict(games={}, emotes=market))
        self.assertEqual((result["emote_positions"], result["distinct_emotes"]), (2, 1))
        with patch.object(rp, "get", side_effect=[pages[0]] * 2), self.assertRaises(ValueError):
            rp.emotes(2)
        with patch.object(rp, "get", return_value=dict(data=[dict(emote, assetType=2)])), self.assertRaises(ValueError):
            rp.emotes(1)

    @patch.object(rp.time, "sleep")
    def test_only_retry_missing_metadata(self, sleep):
        pages = [dict(data=[detail(1)]), dict(data=[detail(2)])]
        with patch.object(rp, "get", side_effect=pages) as get:
            self.assertEqual(set(rp.join(rp.game_details([1, 2, "2"]))), {"1", "2"})
        self.assertEqual(get.call_args_list[0].args[0], rp.GAME_ENDPOINT + "1,2")
        self.assertEqual(get.call_args_list[1].args[0], rp.GAME_ENDPOINT + "2")
        with patch.object(rp, "get", return_value=dict(data=[])), self.assertRaisesRegex(ValueError, "Missing"):
            rp.game_details(["1"])
        with patch.object(rp, "get", return_value=dict(data=[detail(3)])), self.assertRaises(ValueError):
            rp.game_details(["1"])
        with patch.object(rp, "get") as get, self.assertRaises(ValueError):
            rp.game_details(["1&other=99"])
        get.assert_not_called()

    @patch.object(rp.time, "sleep")
    def test_named_lookup_filters_sponsors_and_rechecks_wording(self, sleep):
        pages = [feed(listing(1), listing(2), listing(8, paid=True)), feed(listing(2), listing(3))]
        details = dict(data=[detail(1, "Party", "MOON... dance!"), detail(2, "Moon dancer"),
                             detail(3, "Moon Dance", "moon\ndance")])
        with patch.object(rp, "get", side_effect=pages + [details]) as get:
            data = rp.targeted("Moon dance")
        self.assertEqual(list(data["games"]), ["1", "2", "3"])
        self.assertEqual([p["query"] for p in data["pages"]], ["Moon dance", '"Moon dance"'])
        self.assertEqual(get.call_args_list[-1].args[0], rp.GAME_ENDPOINT + "1,2,3")
        self.assertEqual([(r["id"], r["title"], r["description"]) for r in rp.matches(data)],
                         [("3", True, False), ("1", False, True)])
        with patch.object(rp, "get", side_effect=[feed(), feed(listing(1)), dict(data=[detail(1)])]):
            self.assertEqual(len(rp.matches(rp.targeted("moon dance"))), 1)
        with patch.object(rp, "get", return_value=feed()) as get:
            empty = rp.targeted("moon dance")
            self.assertEqual(empty["games"], {})
            self.assertEqual([p["ids"] for p in empty["pages"]], [[], []])
            self.assertEqual(get.call_count, 2)

    @patch.object(rp.time, "sleep")
    def test_bounded_retry_and_no_credentials(self, sleep):
        error = HTTPError(rp.CATALOG, 429, "rate", {"Retry-After": "70"}, None)
        with patch.object(rp.urllib.request, "urlopen", side_effect=[error, io.BytesIO(b'{"data":[]}')]):
            self.assertEqual(rp.get(rp.CATALOG), {"data": []})
        sleep.assert_called_once_with(70)
        with patch.object(rp.urllib.request, "urlopen", return_value=io.BytesIO(b'{"errors":[{}]}')), \
                self.assertRaises(ValueError):
            rp.get(rp.CATALOG)
        with patch.object(rp.urllib.request, "urlopen") as request, self.assertRaises(ValueError):
            rp.get("https://example.org/")
        request.assert_not_called()

    def test_match_provenance_and_replay(self):
        chart_rows = [listing(1, "Singing turtles"), listing(2, "Bright Clouds"),
                      listing(3, "Bright Clouds"), listing(4, "Singing Turtles Festival")]
        entries, receipts = rp.index([record(chart_rows)])
        details = [detail(1, "Festival", "Watch the moon dance!"), detail(2, "Bright Clouds"),
                   detail(3, "Bright Clouds"), detail(4, "Turtles Festival", owner=21)]
        data = dict(charts=receipts, games=rp.join(metadata(details), entries),
                    emotes=dict(items=[dict(id=7, name="Watch the Moon Dance")]))
        result = rp.compare(data)
        self.assertEqual(result["description_count"], 1)
        self.assertEqual(result["observed_terms"]["watch the moon dance"],
                         dict(descriptions=["1"], emotes=["7"]))
        # Even two games with the same owner stay visible in the descriptive summary.
        self.assertEqual(result["repeated_titles"], [dict(phrase="bright clouds", titles=["2", "3"])])
        self.assertEqual(rp.references(data, result, ["singing turtles"])["singing turtles"]["titles"], ["1", "4"])
        self.assertEqual(rp.tokens("Ｗe’re ready!"), ["we're", "ready"])
        with TemporaryDirectory() as tmp, patch.object(rp, "get") as get, \
                patch.object(sys, "argv", ["roblox_phrases.py", "--replay", tmp]):
            rp.write(Path(tmp, "discovery.json"), data)
            rp.write(Path(tmp, "phrases.json"), result)
            rp.main()
            old = dict(result, shared=[], single_words={})
            del old["observed_terms"]
            rp.write(Path(tmp, "phrases.json"), old)
            rp.main()
            old["repeated_titles"][0]["titles"] = ["4"]
            rp.write(Path(tmp, "phrases.json"), old)
            with self.assertRaisesRegex(ValueError, "historical sources"):
                rp.main()
            rp.write(Path(tmp, "phrases.json"), {})
            with self.assertRaisesRegex(ValueError, "Mismatch"):
                rp.main()
        get.assert_not_called()

    @patch.object(rp.time, "sleep")
    def test_marketplace_follows_all_pages_and_rejects_gaps_or_cycles(self, sleep):
        def page(i, cursor):
            return dict(data=[dict(id=i, assetType=61, name=f"Emote {i}")], nextPageCursor=cursor)
        pages = [page(i, str(i)) for i in range(1, 8)] + [page(8, None)]
        with patch.object(rp, "get", side_effect=pages) as get:
            market = rp.emotes()
        self.assertFalse(market["hasMore"])
        self.assertEqual(market["pages"], 8)
        self.assertEqual(get.call_count, 8)
        self.assertEqual(market["items"][-1]["position"], 8)
        for bad in [dict(data=[], nextPageCursor="next"), page(2, "1"), page(1, "new"),
                    page(2, False), dict(data=pages[1]["data"])]:
            with self.subTest(bad=bad), patch.object(rp, "get", side_effect=[pages[0], bad]), \
                    self.assertRaises(ValueError):
                rp.emotes()
        with patch.object(rp, "get") as get:
            for count in [0, -1, True, "5"]:
                with self.assertRaises(ValueError):
                    rp.emotes(count)
            get.assert_not_called()

    def test_index_resolves_every_length_and_every_source_without_overlap(self):
        original = record([listing(1, "Clouds")])
        variant = record([listing(1, "New chart alias")], "up-and-coming")
        chart, receipts = rp.index([original, variant])
        long = " ".join(f"word{i}" for i in range(45))
        details = [detail(1, "Creator changed title", "The lone comet flies\nacross distant stars")]
        data = dict(charts=receipts, games=rp.join(metadata(details), chart),
                    emotes=dict(items=[dict(id=2, name="Unique"), dict(id=2, name=long)]))
        result = rp.compare(data)
        rows = result["observed_terms"]
        self.assertEqual(rows["clouds"], {"titles":["1"]})
        self.assertEqual(rows["comet"], {"descriptions":["1"]})
        self.assertEqual(rows[long], {"emotes":["2"]})
        self.assertEqual(rows["unique"], {"emotes":["2"]})
        middle = " ".join(long.split()[1:-1])
        selected = rp.references(data, result, ["chart alias", "Creator changed", "lone comet", middle])
        self.assertEqual(selected["chart alias"]["titles"], ["1"])
        self.assertEqual(selected["creator changed"]["titles"], ["1"])
        self.assertEqual(selected["lone comet"]["descriptions"], ["1"])
        self.assertEqual(selected[middle]["emotes"], ["2"])
        for bad in ["com", "flies across", "clouds unique", "invented", "virlo_tkn_123"]:
            with self.subTest(term=bad), self.assertRaises(ValueError):
                rp.references(data, result, [bad])
        with patch.object(rp, "get", return_value=feed()), patch.object(rp.time, "sleep"):
            self.assertEqual(rp.targeted(middle)["term"], middle)

    def test_standalone_targeted_search_requires_observation(self):
        with TemporaryDirectory() as tmp, patch.object(rp, "get") as get:
            root = Path(tmp)
            data = dict(games={}, emotes=dict(items=[dict(id=8, name="Dance")]))
            rp.write(root / "discovery.json", data)
            rp.write(root / "phrases.json", rp.compare(data))
            args = ["roblox_phrases.py", "--live", str(root / "check"), "--observed", tmp, "--search", "absent"]
            with patch.object(sys, "argv", args), self.assertRaisesRegex(ValueError, "observed wording"):
                rp.main()
            get.assert_not_called()
            self.assertFalse((root / "check").exists())
