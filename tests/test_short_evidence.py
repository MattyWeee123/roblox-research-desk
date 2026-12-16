from unittest import TestCase
import short_evidence as se


class MergeTests(TestCase):
    def setUp(self):
        self.row = dict(id="abc123def45",url="https://www.youtube.com/shorts/abc123def45",
                        platform="youtube",stats={"views":55}, thumbnail_url="omit", caption="omit")

    def test_duplicate_and_recovery_only_when_missing(self):
        row = self.row
        later = dict(row,published_at="2025-03-03T23:30:00-08:00",stats={"views":99})
        result, = se.merge([[row],[later]],lambda _: self.fail("paid or unnecessary lookup"))
        self.assertEqual(result["views"],55)
        self.assertEqual(result["pages"],[1,2])
        self.assertEqual(result["published"][:10],"2025-03-04")
        self.assertNotIn("omit",str(result))
        result, = se.merge([[row]],lambda _: "2025-03-04T07:30:00Z")
        self.assertEqual(result["date_source"],"youtube")

    def test_conflicts_and_wrong_urls(self):
        row = self.row
        r, = se.merge([[dict(row,published_at=f"2026-01-0{i}T01:00:00Z") for i in (1,2,1)]])
        self.assertEqual(r["date_source"],"conflict")
        self.assertIsNone(r["published"])
        for bad in ("https://example.com/shorts/abc123def45",row["url"]+"?t=a",row["url"][:-1]+"6"):
            with self.assertRaises(ValueError):
                se.merge([[dict(row,url=bad)]])

    def test_page_identity_and_time(self):
        page = ('"videoId":"abc123def45"<meta itemprop="uploadDate" content="2026-01-01T18:00:00-08:00">'
                '"publishDate":"2026-01-01T18:00:00-08:00"')
        self.assertTrue(se.public_date(page,self.row["id"]).startswith("2026-01-02"))
        self.assertIsNone(se.public_date(page,"xyz"))
        self.assertIsNone(se.public_date(page.replace("18:","19:",1),self.row["id"]))
        self.assertIsNone(se.stamp("2026-01-02"))
