"""The device exercise contains no study cases and cannot produce a ballot."""
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest

from study import distribution, review_round


PAGE = Path(__file__).resolve().parents[1] / "study" / "device-check.zh-CN.html"
FILENAME = "device-check-only.json"
PAYLOAD = {"protocol": "fcb-device-check/1", "practice_only": True, "submit": False}


class Tags(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags = []

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))


class DeviceCheckTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.page = PAGE.read_text(encoding="utf-8")
        parser = Tags()
        parser.feed(cls.page)
        cls.tags = parser.tags

    def test_only_unrelated_shape_and_color_controls(self):
        inputs = [(a["type"], a["name"], a["value"]) for tag, a in self.tags if tag == "input"]
        self.assertEqual(inputs, [("radio", "shape", x) for x in ("圆形", "三角形", "正方形")]
                         + [("checkbox", "color", x) for x in ("蓝色", "橙色", "紫色")])
        self.assertIn('lang="zh-CN"', self.page)
        self.assertIn("请勿提交练习文件", self.page)
        for term in ("FamilyCoordBench", "家人", "家庭", "接手", "登记", "助手", "授权", "回执",
                     "交接", "答应", "许可", "回复", "问卷代号", "consent", "votes"):
            self.assertNotIn(term, self.page)
        ids = [a["id"] for _, a in self.tags if "id" in a]
        self.assertCountEqual(ids, set(ids))
        for control in ("shape-skip", "color-skip", "skip-download", "found", "missing", "restart"):
            self.assertIn(control, ids)

    def test_single_offline_file_has_no_request_or_storage_dependencies(self):
        for tag, attrs in self.tags:
            self.assertNotIn(tag, ("form", "iframe", "link", "object", "embed", "img"))
            self.assertFalse({"src", "srcset", "href", "action"} & attrs.keys())
        for rule in ("default-src 'none'", "connect-src 'none'", "form-action 'none'", "base-uri 'none'"):
            self.assertIn(rule, self.page)
        for marker in ("https:", "http:", "fetch(", "XMLHttpRequest", "localStorage", "sessionStorage",
                       "indexedDB", "navigator.", "document.cookie", "WebSocket", "Date.now", "Math.random"):
            self.assertNotIn(marker, self.page)

    def test_fixed_practice_file_rejected_by_both_inboxes(self):
        raw = re.search(r'<script type="application/json" id="sample">(.*?)</script>', self.page)[1]
        self.assertEqual(json.loads(raw), PAYLOAD)
        self.assertIn("link.download = '" + FILENAME + "'", self.page)
        with TemporaryDirectory() as temp:
            root = Path(temp)
            inbox, out = root / "inbox", root / "restored"
            inbox.mkdir()
            (inbox / FILENAME).write_text(raw, encoding="utf-8")
            prepared = distribution.prepare(root / "source", out=root / "delivery")
            with self.assertRaisesRegex(ValueError, "unknown return code"):
                distribution.restore(root / "source", root / "delivery", inbox, out,
                                     expected_digest=prepared["digest"])
            self.assertFalse(out.exists())
            with self.assertRaises(ValueError):
                review_round._judge_files(inbox)

    @unittest.skipUnless(os.getenv("FCB_DEVICE_BROWSER") and shutil.which("node"),
                         "optional local browser check needs a browser executable and Node with Playwright")
    def test_real_download_keyboard_touch_and_unavailable_download(self):
        result = subprocess.run([shutil.which("node"), "-e", _BROWSER, os.environ["FCB_DEVICE_BROWSER"],
                                 PAGE.as_uri()], capture_output=True, timeout=45)
        self.assertEqual(result.returncode, 0, result.stderr.decode(errors="replace")[:1200])
        samples = json.loads(result.stdout)
        self.assertEqual(samples, [{"name": FILENAME, "payload": PAYLOAD}]*2)


_BROWSER = r"""
const {chromium} = require('playwright');
const fs = require('fs');
const assert = require('assert').strict;
(async () => {
  const browser = await chromium.launch({executablePath:process.argv[1], headless:true,
                                          args:['--disable-background-networking']});
  const files = [];
  const problems = [];
  try {
    for (const mobile of [false, true]) {
      const context = await browser.newContext({offline:true, acceptDownloads:true, hasTouch:mobile,
        isMobile:mobile, viewport:mobile?{width:320,height:640}:{width:1100,height:800}});
      const page = await context.newPage();
      page.setDefaultTimeout(4000);
      page.on('pageerror', e=>problems.push(e.message));
      page.on('request', r=>{if (!/^(file|blob):/.test(r.url())) problems.push(r.url())});
      await page.goto(process.argv[2]);
      const at = id => page.locator('#'+id);
      const key = name => page.keyboard.press(name);
      const fits = async () => assert(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth));
      await fits();
      assert(await at('shape-next').isDisabled());
      if (!mobile) {
        await key('Tab'); await key('ArrowRight'); await key('Tab'); await key('Enter');
        assert(await at('color').isVisible());
        await key('Tab'); await key('Space'); await key('Tab'); await key('Space');
        await key('Tab'); await key('Tab'); await key('Enter');
        assert.equal(await at('picked-shape').textContent(),'三角形');
        assert.equal(await at('picked-color').textContent(),'蓝色、橙色');
      } else {
        await page.getByText('圆形',{exact:true}).tap();
        await at('shape-skip').tap();
        await page.getByText('蓝色',{exact:true}).tap();
        await page.getByText('蓝色',{exact:true}).tap();
        assert(await at('color-next').isDisabled());
        await at('color-skip').tap();
        assert.equal(await at('picked-shape').textContent(),'已跳过');
        assert.equal(await at('picked-color').textContent(),'已跳过');
      }
      assert(await at('download').isVisible());
      assert(await at('found').isHidden());
      const event = page.waitForEvent('download');
      if (mobile) await at('export').tap();
      else {await key('Tab'); await key('Enter');}
      const file = await event;
      files.push({name:file.suggestedFilename(),payload:JSON.parse(fs.readFileSync(await file.path(),'utf8'))});
      assert(await at('finish').isHidden());
      await at('missing').click();
      assert(await at('help').isVisible());
      await fits();
      await at('found').click();
      assert(await at('finish').isVisible());
      await at('restart').click();
      assert.equal(await page.locator('input:checked').count(), 0);
      await at('shape-skip').click();
      await at('color-skip').click();
      await page.evaluate(()=>{URL.createObjectURL=()=>{throw new Error('blocked')}});
      await at('export').click();
      assert(await at('found').isHidden());
      assert(await at('help').isVisible());
      await at('skip-download').click();
      assert((await at('result').textContent()).includes('没有确认'));
      await context.close();
    }
    assert.deepEqual(problems, []);
    process.stdout.write(JSON.stringify(files));
  } finally { await browser.close(); }
})().catch(e=>{console.error(e);process.exitCode=1});
"""
