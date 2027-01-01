"""Temporary demonstration packets only. No invitations, people or participant files."""
from contextlib import redirect_stdout
from datetime import date, timedelta
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from study import distribution as d


def page_form(html):
    return json.loads(html.split("const form=", 1)[1].split(", votes=[]", 1)[0])


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


def demo_reply(html):
    """Produce the original browser schema without relying on a JS installation."""
    form = page_form(html)
    votes = []
    for i, card in enumerate(form["cards"]):
        if "instructions" in form:
            actions = (None, "unknown", [], card["choices"][:2])[i % 4]
            row = dict(code=card["code"], actions=actions)
        elif "reading" in form["options"]:
            opts = form["options"]
            row = dict(code=card["code"], reading=opts["reading"][0][0],
                       realism=opts["realism"][0][0], actions=[opts["actions"][0][0]])
        else:
            row = dict(code=card["code"], burden=form["options"]["burden"][0],
                       realism=form["options"]["realism"][0], actions=card["choices"][:1])
        votes.append(row)
    return dict(form=form, votes=votes, consent=True)


# Run only the freshly generated demonstration scripts. A small DOM exercises
# actual event handlers, choices, consent, final JSON and download names offline.
_DOM = r"""
const input=JSON.parse(require('fs').readFileSync(0,'utf8'));
class Element {
 constructor(tag){this.tag=tag;this.children=[];}
 focus(){} click(){} append(...xs){this.children.push(...xs);}
 set textContent(text){this.children=text?[text]:[];}
 get firstChild(){return this.children[0];}
 removeChild(child){if(this.firstChild!==child)throw Error('wrong element');this.children.shift();}
 inputs(){return this.tag==='input'?[this]:this.children.flatMap(c=>c instanceof Element?c.inputs():[]);}
}
function run(script){
 const nodes={};let output,download;
 const doc={getElementById:id=>nodes[id]||(nodes[id]=new Element(id)),
            createElement:tag=>{const el=new Element(tag);if(tag==='a')download=el;return el;},
            querySelector:tag=>new Element(tag)};
 class LocalBlob {constructor(parts){output=parts.join('');}}
 const url={createObjectURL:()=>'',revokeObjectURL:()=>{}};
 const legacyObject={prototype:Object.prototype};
 new Function('document','URL','Blob','setTimeout','Object',script)(doc,url,LocalBlob,()=>0,legacyObject);
 nodes.begin.onclick();
 for(let n=0;n<40&&(!nodes.finish||nodes.finish.hidden!==false);n++){
   const boxes=nodes.fields?nodes.fields.children:[nodes.choices];
   for(const group of boxes){
     const inputs=group.inputs(), input=inputs[n%inputs.length];input.checked=true;input.onchange();
   }
   if(nodes.next.disabled)throw Error('incomplete choices');
   nodes.next.onclick();
 }
 if(!nodes.finish||nodes.finish.hidden!==false)throw Error('form did not finish');
 (nodes.save||nodes.export).onclick();
 const data=JSON.parse(output);
 if(download.download!==data.form.code+'.json')throw Error('wrong export name');
 return data;
}
process.stdout.write(JSON.stringify(input.map(run)));
"""


def run_form_scripts(scripts, harness=_DOM):
    # The first Node process on a hosted Windows runner can take over 10 s to start.
    result = subprocess.run([shutil.which("node"), "-e", harness],
                            input=json.dumps(scripts).encode(), capture_output=True,
                            check=True, timeout=30)
    return json.loads(result.stdout)


class DistributionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        work = TemporaryDirectory()
        cls.addClassCleanup(work.cleanup)
        cls.root = Path(work.name)
        cls.sources, cls.out = cls.root / "source", cls.root / "distribution"
        cls.summary = d.prepare(cls.sources, out=cls.out)
        cls.index = d.timing._load(cls.out / "admin" / "manifest.json")["entries"]
        cls.pages = []
        for item in cls.index:
            with ZipFile(cls.out / item["envelope"]) as archive:
                cls.pages.append(archive.read("review.html").decode("utf-8"))

    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.folder = Path(work.name)
        self.inbox = self.folder / "inbox"
        self.inbox.mkdir()
        self.returns = self.folder / "restored"

    def test_only_two_files_in_each_unlabelled_zip(self):
        self.assertEqual(self.summary["version"], "fcb-review-distribution/2")
        self.assertEqual((self.summary["mode"], self.summary["groups"], self.summary["envelopes"]),
                         ("demo", 6, 12))
        self.assertEqual(self.summary["question_presentations"], 162)
        self.assertEqual(self.summary["digest"],
                         sha256((self.out / "admin" / "summary.json").read_bytes()).hexdigest())
        self.assertEqual({r["group"] for r in self.index}, set(d.GROUPS))
        self.assertEqual(len({r["code"] for r in self.index}), 12)
        for row, html in zip(self.index, self.pages, strict=True):
            package = self.out / row["envelope"]
            self.assertEqual(row["envelope"], "envelopes/" + row["code"] + ".zip")
            self.assertEqual(sha256(package.read_bytes()).hexdigest(), row["sha256"])
            with ZipFile(package) as archive:
                self.assertEqual(archive.namelist(), ["review.html", "README.txt"])
                self.assertEqual(archive.comment, b"")
                self.assertTrue(all(z.date_time == (1980, 1, 1, 0, 0, 0) for z in archive.infolist()))
                note = archive.read("README.txt").decode("utf-8")
            original = self.sources / row["group"] / (row["role"] + ".html")
            self.assertEqual(sha256(original.read_bytes()).hexdigest(), row["source_sha256"])
            source = page_form(original.read_text(encoding="utf-8"))
            reduced = {k: v for k, v in source.items() if k not in ("role", "version")}
            public = page_form(html)
            self.assertEqual(public.pop("format"), 2)
            if row["group"] == "timing-01":
                codes = [card.pop("code") for card in public["cards"]]
                self.assertEqual(len(set(codes)), 10)
                for code in codes:
                    self.assertRegex(code, r"^[0-9a-f]{20}$")
            elif row["group"].startswith("members-"):
                reading = public["options"]["reading"]
                self.assertEqual(dict(reading), {"confirm": "已经答应", "ask": "还没决定", "stop": "这次不接"})
                self.assertEqual([k for k, _ in reading], [k for k, _ in reduced["options"]["reading"]])
                for hint in ("可以定给本人", "应再问本人", "不应再问本人"):
                    self.assertNotIn(hint, html)
                public["options"]["reading"] = reduced["options"]["reading"]
            self.assertEqual(public, reduced)
            self.assertEqual(row["questions"], len(reduced["cards"]))
            self.assertIn(row["code"], note)
            self.assertIn("独立作答", note)
            self.assertIn("导出", note)
            self.assertIn("凭下方代号申请撤回", html)
            self.assertIn("我已满 18 岁", html)
            self.assertIn("default-src 'none'", html)
            for text in ("admin.json", "manifest", "nonce", "form.role", "FamilyCoordBench",
                         '"role"', '"group"', '"version"', "fcb-", "qwen05", "qwen3b", "expected",
                         "reference_answer", "http:", "https:", "localStorage", "Object.hasOwn(",
                         ".replaceChildren(", *d.GROUPS):
                self.assertNotIn(text, html + note)

    def _roundtrip(self, responses):
        for i, data in enumerate(responses):
            save(self.inbox / f"renamed-{i}.json", data)
        report = d.restore(self.sources, self.out, self.inbox, self.returns,
                           expected_digest=self.summary["digest"])
        self.assertEqual((report["restored"], report["complete_pairs"]), (12, 6))
        for entry, submitted in zip(self.index, responses, strict=True):
            original = page_form((self.sources / entry["group"] / (entry["role"] + ".html"))
                                 .read_text(encoding="utf-8"))
            votes = submitted["votes"]
            if entry["group"] == "timing-01":
                self.assertEqual([r["code"] for r in votes], [c["code"] for c in submitted["form"]["cards"]])
                votes = [r["actions"] for r in votes]
            self.assertEqual(d.timing._load(self.returns / entry["restored"]),
                             dict(submitted, form=original, votes=votes))
        for name in d.GROUPS:
            root, answers = self.sources / name, self.returns / name
            tool = d.timing if name == "timing-01" else d.world if name == "world-01" else d.members
            result = tool.score(root, answers / "A.json", answers / "B.json", self.folder / name)
            self.assertEqual(result["status"], "demonstration_only")
            self.assertFalse(result["verified_human_participation"])

    def test_restored_files_work_in_all_original_scorers(self):
        self._roundtrip([demo_reply(html) for html in self.pages])

    def test_timing_position_binding_and_old_returns(self):
        data = demo_reply(self.pages[0])
        first, paired = data["form"]["cards"][0], data["form"]["cards"][5]
        self.assertEqual(first["choices"], paired["choices"])
        self.assertNotEqual(first["code"], paired["code"])
        data["votes"][0], data["votes"][5] = data["votes"][5], data["votes"][0]
        save(self.inbox / "swapped.json", data)
        with self.assertRaisesRegex(ValueError, "order"):
            d.restore(self.sources, self.out, self.inbox, self.returns)
        old = demo_reply(self.pages[-1])
        del old["form"]["format"]
        save(self.inbox / "swapped.json", old)
        with self.assertRaisesRegex(ValueError, "changed form"):
            d.restore(self.sources, self.out, self.inbox, self.returns)
        self.assertFalse(self.returns.exists())

    @unittest.skipUnless(shutil.which("node"), "optional browser script smoke test requires Node")
    def test_browser_handlers_export_twelve_distinct_compatible_forms(self):
        scripts = [html.split("<script>", 1)[1].split("</script>", 1)[0] for html in self.pages]
        self._roundtrip(run_form_scripts(scripts))

    def test_repeat_pack_does_not_change_sources_or_read_returns(self):
        src = self.folder / "sources"
        shutil.copytree(self.sources, src)
        (src / "world-01" / "unused-local-note.json").write_text("not an input", encoding="utf-8")
        original = {p: p.read_bytes() for p in src.rglob("*") if p.is_file()}
        second = self.folder / "other"
        self.assertEqual(d.pack(src, second), self.summary)
        self.assertEqual({p: p.read_bytes() for p in src.rglob("*") if p.is_file()}, original)
        for name in self.out.rglob("*"):
            if name.is_file():
                self.assertEqual(name.read_bytes(), (second / name.relative_to(self.out)).read_bytes())
        with self.assertRaises(ValueError):
            d.pack(src, second)
        with self.assertRaises(ValueError):
            d.pack(src, src / "nested")
        with self.assertRaises(ValueError):
            d.verify(src, second, expected_digest="0" * 64)

    def test_fail_closed_on_source_or_archive_changes(self):
        source, out = self.folder / "source", self.folder / "distribution"
        shutil.copytree(self.sources, source)
        shutil.copytree(self.out, out)
        for rel in ("timing-01/admin.json", "members-01/A.html", "members-04/admin.json", "world-01/B.html"):
            path = source / rel
            original = path.read_bytes()
            path.write_bytes(original + b" ")
            with self.assertRaises(ValueError):
                d.pack(source, self.folder / "invalid")
            self.assertFalse((self.folder / "invalid").exists())
            path.write_bytes(original)
        for rel in ("admin/manifest.json", "admin/summary.json", "admin/README.zh-CN.md", self.index[0]["envelope"]):
            path = out / rel
            original = path.read_bytes()
            path.write_bytes(original + b" ")
            with self.assertRaises(ValueError):
                d.verify(source, out)
            path.write_bytes(original)
        (out / "envelopes" / "extra.json").write_text("{}", encoding="utf-8")
        with self.assertRaises(ValueError):
            d.restore(source, out, self.inbox, self.returns)
        self.assertFalse(self.returns.exists())

    def test_consent_cross_batch_duplicates_and_no_overwrite(self):
        first = self.inbox / "first.json"
        second = self.inbox / "second.json"
        save(first, demo_reply(self.pages[0]))
        for edit in (
            lambda v: v.update(consent=1),
            lambda v: v.update(extra=True),
            lambda v: v["form"].update(role="A"),
            lambda v: v["form"].update(code="0" * 16),
            lambda v: v["form"].update(mode="human"),
            lambda v: v["votes"].pop(),
            lambda v: v["votes"].reverse(),
            lambda v: v["votes"][0].update(actions=["unauthorized"]),
        ):
            data = demo_reply(self.pages[-1])
            edit(data)
            save(second, data)
            with self.assertRaises(ValueError):
                d.restore(self.sources, self.out, self.inbox, self.returns)
            self.assertFalse(self.returns.exists())
        second.write_bytes(first.read_bytes())
        with self.assertRaisesRegex(ValueError, "duplicate"):
            d.restore(self.sources, self.out, self.inbox, self.returns)
        second.unlink()
        result = d.restore(self.sources, self.out, self.inbox, self.returns)
        self.assertEqual((result["restored"], result["complete_pairs"]), (1, 0))
        with self.assertRaises(ValueError):
            d.restore(self.sources, self.out, self.inbox, self.returns)

    def test_active_retention_required_without_creating_a_formal_batch(self):
        for date_text in (None, date.today().isoformat(), (date.today() - timedelta(days=2)).isoformat()):
            with self.assertRaises(ValueError):
                d._retention("human", date_text)
        future = (date.today() + timedelta(days=3)).isoformat()
        d._retention("human", future)
        notice = d._notice(dict(mode="human", keep_until=future, code="example")).decode()
        for term in (future, "撤回", "补偿", "保管", "受限目录", "删除", "交回"):
            self.assertIn(term, notice)
        with self.assertRaises(ValueError):
            d._retention("demo", future)
        with self.assertRaises(ValueError):
            d.verify(self.sources, self.out, mode="human")
        with self.assertRaises(ValueError):
            d.members._private("human", Path(d.__file__).parent)

    def test_cli_verify_and_partial_restore(self):
        save(self.inbox / "one.json", demo_reply(self.pages[3]))
        stream = StringIO()
        with redirect_stdout(stream):
            args = [str(self.sources), str(self.out)]
            d.main(["verify", *args, "--digest", self.summary["digest"]])
            d.main(["restore", *args, str(self.inbox), str(self.returns)])
        reports = [json.loads(line) for line in stream.getvalue().splitlines()]
        self.assertEqual(reports[0], self.summary)
        self.assertEqual(reports[1]["restored"], 1)
        self.assertNotIn(self.index[3]["code"], stream.getvalue())


if __name__ == "__main__":
    unittest.main()
