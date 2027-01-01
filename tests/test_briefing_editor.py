"""Verify the offline organizer editor against temporary synthetic settings."""

import json
import os
import shutil
import subprocess
import unittest
from datetime import datetime, time, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from tempfile import TemporaryDirectory

from study import briefing, briefing_check, distribution

PAGE = Path(__file__).resolve().parents[1] / "study" / "briefing-editor.zh-CN.html"


class Fields(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags = []
        self.ids = []
        self.external = []
        self.policy = ""

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        values = dict(attrs)
        if "id" in values:
            self.ids.append(values["id"])
        if {"src", "href", "action", "srcset"} & values.keys():
            self.external.append(tag)
        if values.get("http-equiv") == "Content-Security-Policy":
            self.policy = values["content"]


class BriefingEditorTests(unittest.TestCase):
    def test_default_page_has_no_contact_details_or_saved_configuration(self):
        parser = Fields()
        html = PAGE.read_text("utf-8")
        parser.feed(html)
        self.assertEqual(parser.tags.count("script"), 1)
        self.assertFalse(parser.external)
        self.assertNotIn("form", parser.tags)
        self.assertEqual(len(parser.ids), len(set(parser.ids)))
        for directive in (
            "default-src 'none'",
            "connect-src 'none'",
            "form-action 'none'",
        ):
            self.assertIn(directive, parser.policy)
        for value in (
            "localStorage",
            "sessionStorage",
            "indexedDB",
            "document.cookie",
            "navigator.clipboard",
            "innerHTML",
            "sendBeacon",
            ".download",
            "fetch(",
        ):
            self.assertNotIn(value, html)
        self.assertNotRegex(html, "[0-9a-f]{64}")
        self.assertIn(briefing.VERSION, html)
        for key in distribution.GROUPS:
            self.assertIn(key, html)

    @unittest.skipUnless(shutil.which("node"), "Node is optional")
    def test_browser_script_parses(self):
        js = PAGE.read_text("utf-8").split("<script>")[1].split("</script>")[0]
        result = subprocess.run(
            [shutil.which("node"), "--check"],
            input=js.encode(),
            capture_output=True,
            check=False,
            timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stderr[:800])

    @unittest.skipUnless(
        os.getenv("FCB_DEVICE_BROWSER") and shutil.which("node"),
        "optional local browser check needs a browser executable and Node with Playwright",
    )
    def test_browser_configuration_round_trip(self):
        with TemporaryDirectory() as sandbox:
            root = Path(sandbox)
            source, envelopes = root / "sources", root / "envelopes"
            deletion = datetime.now(timezone.utc).date() + timedelta(days=35)
            package = distribution.prepare(
                source, out=envelopes, mode="human", keep_until=str(deletion)
            )
            draft = briefing.template()
            draft.update(dict.fromkeys(briefing._FIELDS, "虚构组织安排"))
            draft.update(distribution_digest=package["digest"])
            draft["compensation"] = dict.fromkeys(briefing._PAY, "无")
            due = datetime.combine(deletion - timedelta(days=10), time(13, 20))
            for row in draft["groups"].values():
                row.update(
                    minutes=15,
                    return_by=due.astimezone().isoformat(timespec="minutes"),
                    withdraw_through=str(deletion - timedelta(days=1)),
                    delete_on=str(deletion),
                )
            result = subprocess.run(
                [
                    shutil.which("node"),
                    "-e",
                    _BROWSER,
                    os.environ["FCB_DEVICE_BROWSER"],
                    PAGE.as_uri(),
                ],
                input=json.dumps(draft).encode(),
                capture_output=True,
                check=False,
                timeout=45,
            )
            self.assertEqual(result.returncode, 0, result.stderr[:1000])
            initial, updated = json.loads(result.stdout)
            self.assertEqual(initial, briefing.template())
            draft["organizer"] = "测试组织甲"
            self.assertEqual(updated, draft)
            path = root / "settings.json"
            path.write_text(json.dumps(updated), encoding="utf-8")
            options = {"expected_digest": package["digest"]}
            status = briefing_check._check(source, envelopes, path, **options)
            self.assertEqual(status, {"status": "valid", "invalid": [], "missing": []})
            out = root / "notices"
            briefing.prepare(source, envelopes, path, out, **options)
            briefing.verify(source, envelopes, path, out, **options)


_BROWSER = r"""
const {chromium}=require("playwright"), assert=require("node:assert/strict"),fs=require("node:fs");
const draft=JSON.parse(fs.readFileSync(0,"utf8"));
(async()=>{
 const browser=await chromium.launch({executablePath:process.argv[1],headless:true,
    args:["--disable-background-networking"]});
 try{
  const events=[];
  const page=await browser.newPage({viewport:{width:360,height:820}});
  page.on("download",()=>events.push("download"));
  page.on("pageerror",()=>events.push("pageerror"));
  page.on("request",r=>{if(!r.url().startsWith("file:"))events.push("network")});
  await page.goto(process.argv[2]);
  const initial=await page.evaluate(()=>config());
  assert.equal(await page.evaluate(()=>missing().length),37);
  const load=async src=>{
   await page.evaluate(()=>document.querySelector("#fileStatus").textContent="");
   await page.setInputFiles("#file",{buffer:Buffer.from(src),mimeType:"application/json",name:"a.json"});
   await page.waitForFunction(()=>document.querySelector("#fileStatus").textContent!=="");
  };
  const text=JSON.stringify(draft);
  await load(text);
  assert.deepEqual(await page.evaluate(()=>config()),draft);
  await load('{"organizer":"other",'+text.slice(1));
  assert.ok((await page.textContent("#fileStatus")).includes("无法打开"));
  assert.deepEqual(await page.evaluate(()=>config()),draft);
  await page.fill("#entry-organizer","待定");
  await page.locator("nav button").last().click();
  assert.equal(await page.locator("#problems button").count(),1);
  await page.click("#problems button");
  assert.equal(await page.evaluate(()=>document.activeElement.id),"entry-organizer");
  await page.fill("#entry-organizer","测试组织甲");
  for(let n=0;n<4;n++){
   await page.locator("nav button").nth(n).click();
   assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth),true);
  }
  assert.equal(await page.evaluate(()=>missing().length),0);
  await page.evaluate(()=>{window.showSaveFilePicker=undefined});
  await page.click("#save");
  assert.ok((await page.textContent("#saveNote")).includes("手动"));
  await page.click("#reveal");
  const saved=JSON.parse(await page.inputValue("#content"));
  assert.deepEqual(events,[]);
  process.stdout.write(JSON.stringify([initial,saved]));
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
"""
