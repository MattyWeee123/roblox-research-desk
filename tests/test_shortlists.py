"""No live services or stored study data."""
from datetime import datetime, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import shortlists as sl

NOW = datetime(2026,12,15,20,tzinfo=timezone.utc)
URL = "https://www.youtube.com/shorts/abcdefghijk"
REEL = "https://www.instagram.com/reel/REEL"
POST = dict(platform="youtube",url=URL)


def markup(name,url):
    listing = {"@type":"ItemList","name":name,"numberOfItems":1,
               "itemListElement":[{"name":"A clip","position":1,"url":url}]}
    return '<script type="application/ld+json">'+json.dumps(listing)+'</script>'


def html(i):
    ident = "abcdefghij"+str(i)
    return (f'Updated 2026-12-15 04:00 UTC the 2 most viewed Shorts published in the past 7 days '
            f'<span class="pager-info">Page {i} of 2</span>'
            f'<a class="sc" href="/youtube/video/{ident}/clip/"><span class="sr">#{i}</span></a>'
            +markup("Trending YouTube Shorts worldwide","https://chartslist.com/youtube/video/"+ident+"/clip/"))


class ChartTests(TestCase):
    def test_keep_dated_and_reject_future_or_mismatched_buzz(self):
        for url in (URL, REEL):
            page="Updated Dec 14, 2026 "+markup("Most-viewed Instagram Reels this week",url)
            with patch("shortlists._read",return_value=page):
                self.assertEqual(len(sl.buzz(NOW,"instagram")),int(url==REEL))
                self.assertEqual(len(sl.buzz(NOW.replace(day=25),"instagram")),int(url==REEL))
                with self.assertRaises(ValueError):
                    sl.buzz(NOW.replace(day=10),"instagram")

    @patch("shortlists.time.sleep")
    def test_all_pages_and_cannot_mix_snapshots(self,sleep):
        with patch("shortlists._read",side_effect=[html(1),html(2)]):
            self.assertEqual(len(sl.shorts(NOW)),2)
        sleep.assert_called_once_with(5.2)
        for bad in (html(1),html(2).replace("04:00","05:00"),html(2).replace("abcdefghij2","abcdefghij1")):
            with patch("shortlists._read",side_effect=[html(1),bad]),self.assertRaises(ValueError):
                sl.shorts(NOW)

    def test_union_rejects_duplicate_id_and_long_form(self):
        platforms={"youtube":{"videos":{"videos":[POST]}}}
        reel=dict(platform="instagram",url=REEL)
        sample=dict(as_of=NOW.isoformat(),rows=[dict(POST,url=URL+"?v=misleading"),reel,reel,
                    dict(POST,url="https://www.youtube.com/watch?v=abcdefghijk")])
        result=sl.merge(platforms,{"sample":sample})
        self.assertEqual(result["total"],2)
        self.assertEqual(result["extra"],[dict(reel,provider="sample")])

    def test_failed_public_feed_does_not_erase_good_data_or_spend(self):
        with TemporaryDirectory() as tmp, patch("shortlists.viewlify.collect",side_effect=ValueError) as mcp, \
                patch("shortlists.shorts",return_value=[POST]) as yt, patch("shortlists.buzz",side_effect=OSError):
            for _ in range(2):
                r=sl.supplement({},NOW,Path(tmp))
                self.assertEqual(r["unique"]["youtube"],1)
                self.assertIn("viewlify",r["gaps"])
            mcp.assert_called_once()
            yt.assert_called_once()
