"""Keep the offline homepage and its examples aligned with the published replays."""
from base64 import b64encode
import gzip
from hashlib import sha256
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import unittest
from urllib.parse import urlsplit


ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / "index.html"


class Elements(HTMLParser):
    def __init__(self, page):
        super().__init__()
        self.tags = []
        self.feed(page)
        self.close()

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))

    def values(self, key):
        return [attrs[key] for _, attrs in self.tags if key in attrs]


class OverviewTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.page = PAGE.read_text(encoding="utf-8")
        cls.elements = Elements(cls.page)

    def test_both_languages_resolve_from_project_root(self):
        doc = self.elements
        self.assertIn(("html", {"lang": "en"}), doc.tags)
        self.assertIn("language", doc.values("id"))
        self.assertTrue(any("一家人" in text for text in doc.values("data-zh")))
        ids = doc.values("id")
        self.assertEqual(len(ids), len(set(ids)))
        links = set(doc.values("href") + doc.values("data-zh-href"))
        for link in links:
            with self.subTest(link=link):
                url = urlsplit(link)
                self.assertFalse(url.scheme or url.netloc or url.path.startswith("/"))
                if url.path:
                    local = (ROOT / url.path).resolve()
                    self.assertTrue(local.is_relative_to(ROOT) and local.is_file())
                else:
                    self.assertIn(url.fragment, ids)
        self.assertTrue({
            "results/world-en/report.html", "results/world/report.html", "results/timing/report.html",
            "results/try-joint.html", "results/households.html", "archive.html",
            "docs/installation.md", "docs/mcp-practice.md", "docs/joint.md", "docs/joint.zh-CN.md",
            "docs/world.md", "docs/world.zh-CN.md", "docs/timing-protocol.md", "docs/interpretation.md",
            "docs/assistant-bridge.md", "docs/release-criteria.md", "docs/roadmap.zh-CN.md",
            "docs/replication.md", "docs/replication.zh-CN.md",
        } <= links)
        destinations = {attrs["href"]: attrs.get("data-zh-href") for tag, attrs in doc.tags if tag == "a"}
        for report in ("results/try-joint.html", "results/households.html", "results/withdrawal.html",
                       "results/model-results.html", "results/recovery.html", "results/month.html"):
            self.assertEqual(destinations[report], report + "#zh")
        self.assertEqual(destinations["docs/joint.md"], "docs/joint.zh-CN.md")
        self.assertTrue(set(doc.values("aria-controls")) <= set(ids))

    def test_self_contained_scripts_and_style(self):
        self.assertFalse(self.elements.values("src"))
        self.assertIn("default-src 'none'", self.page)
        for tag in ("style", "script"):
            code, = re.findall(f"<{tag}>(.*?)</{tag}>", self.page, re.S)
            digest = b64encode(sha256(code.encode()).digest()).decode()
            self.assertIn(f"{tag}-src 'sha256-{digest}'", self.page)

    def test_day_two_booking_and_deadline_are_distinct(self):
        choices = {"open", "agreement", "no_repair"}
        self.assertEqual(set(self.elements.values("data-choice")), choices)
        self.assertEqual(set(self.elements.values("data-branch")), choices)
        for directory, stall in (("world-en", "Flowers"), ("world", "花摊")):
            report = (ROOT / "results" / directory / "report.html").read_text(encoding="utf-8")
            data = json.loads(report.split('id="data">', 1)[1].split("</script>", 1)[0])
            self.assertEqual(len(data["people"]), 4)
            self.assertEqual(len(data["policies"]), 4)
            self.assertEqual({len(p["days"]) for p in data["policies"]}, {30})
            day = {p["name"]: p["days"][1] for p in data["policies"]}
            checked, stopped = day["agreement"], day["no_repair"]
            self.assertEqual(checked["state"][1], stopped["state"][1])
            self.assertIn(stall, checked["state"][1])
            self.assertEqual([e[0] for e in checked["ledger"]], ["08:31", "08:32"])
            self.assertEqual([e[0] for e in stopped["ledger"]], ["08:31", "08:59"])
            self.assertEqual(checked["handoffs"][0][0], "08:45")
            self.assertFalse(stopped["handoffs"])
            self.assertTrue(checked["clean"] and stopped["pending"])
            for time in ("08:31", "08:32", "08:45", "08:59"):
                self.assertIn(time, self.page)

    def test_four_pickup_conditions_match_both_policies(self):
        # One home, disclosed availability, delivery by the holder only.
        observed = {}
        with gzip.open(ROOT / "results/timing/trajectories.jsonl.gz", "rt", encoding="utf-8") as rows:
            for line in rows:
                row = json.loads(line)
                case, policy, result = row["case"], row["policy"], row["result"]
                if (case["home"], case["notice"], case["route"]) != (800, True, "owner"):
                    continue
                if policy not in ("early", "defer"):
                    continue
                until = 6 if case["short"] else 12
                helper = "new" if case["shock"] else "same"
                key = f"{until}-{helper}"
                alerts = [step["minute"] for step in row["steps"] if step["action"]["op"] == "alert"]
                observed.setdefault(key, {})[policy] = (
                    result["feasible"], result["served"], result["owner_calls"], alerts,
                )
        self.assertEqual(set(self.elements.values("data-scenario")), set(observed))
        self.assertEqual(observed, {
            "6-same": {"early": (True, True, 1, []), "defer": (True, False, 0, [6])},
            "6-new": {"early": (False, False, 1, [8]), "defer": (False, False, 0, [8])},
            "12-same": {"early": (True, True, 1, []), "defer": (True, True, 1, [])},
            "12-new": {"early": (True, True, 2, []), "defer": (True, True, 1, [])},
        })

    def test_wording_counts_from_labels(self):
        raw = (ROOT / "results/interpretation/readings.jsonl").read_text(encoding="utf-8")
        rows = [json.loads(line) for line in raw.splitlines()]
        self.assertIn(f"{len(rows)} replies", self.page)
        readers = ("cautious", "permissive")
        missed = [sum(r["target"] == "yes" and r[k] != "yes" for r in rows) for k in readers]
        false = [sum(r["target"] != "yes" and r[k] == "yes" for r in rows) for k in readers]
        for before, after in (missed, false):
            self.assertIn(f"from {before} to {after}", self.page)
            self.assertRegex(self.page, rf"从 {before} 次.至 {after} 次")
