"""Check anonymous item binding and changes of mind on fresh, offline demo forms."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from study import distribution as d


# No Object.hasOwn or replaceChildren in this deliberately small DOM. Run only
# the scripts produced by this test. No submitted file ever reaches JavaScript.
_REVISE = r"""
const scripts = JSON.parse(require('fs').readFileSync(0, 'utf8'));
class Element {
  constructor(tag) { this.tag = tag; this.children = []; }
  click() {} focus() {}
  append(...values) { this.children.push(...values); }
  set textContent(value) { this.children = value ? [value] : []; }
  get textContent() { return this.children.map(x => typeof x==='string'?x:x.textContent).join(''); }
  boxes() { return this.tag==='input'?[this]:this.children.flatMap(x=>x instanceof Element?x.boxes():[]); }
}
function check(script) {
  const nodes = {};
  const document = {getElementById:id=>nodes[id]||(nodes[id]=new Element(id)),
                    createElement:tag=>new Element(tag), querySelector:tag=>new Element(tag)};
  let output;
  class Blob {constructor(parts) { output=JSON.parse(parts.join('')); }}
  const url={createObjectURL:()=>'', revokeObjectURL:()=>{}};
  new Function('document','URL','Blob','Object','setTimeout',script)(
    document, url, Blob, {prototype:Object.prototype}, ()=>{});
  nodes.begin.onclick();
  let item=0;
  for (let phase=0;phase<40 && (!nodes.finish || nodes.finish.hidden!==false);phase++) {
    const groups=nodes.fields?nodes.fields.children:[nodes.choices];
    for (const group of groups) {
      const boxes=group.boxes();
      const pick=(i,checked=true)=>{ boxes[i].checked=checked; boxes[i].onchange(); };
      if (boxes[0].type==='radio') {
        if (boxes[0].name==='reading' && /可以定给|应再问|不应再问/.test(group.textContent))
          throw Error("action recommendation before attitude judgment");
        pick(0);
        continue;
      }
      const n=boxes.length-3;
      pick(0); pick(n+1);
      if (boxes[0].checked) throw Error("unclear and choice both checked");
      pick(1);
      if (boxes[n+1].checked) throw Error("unclear retained");
      pick(1,false);
      if (!nodes.next.disabled) throw Error("can advance without a decision");
      const answer=item++%4;
      if (answer===3) {pick(1); pick(0);}
      else pick(n+2-answer);
    }
    if (nodes.next.disabled) throw Error("decision not recorded");
    nodes.next.onclick();
  }
  (nodes.save||nodes.export).onclick();
  return output;
}
process.stdout.write(JSON.stringify(scripts.map(check)));
"""


class DistributionIntegrityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        root = Path(tmp.name)
        cls.source, cls.dispatch = root / "source", root / "dispatch"
        cls.digest = d.prepare(cls.source, out=cls.dispatch)["digest"]
        index = json.loads((cls.dispatch / "admin/manifest.json").read_bytes())
        cls.scripts = {}
        for entry in index["entries"]:
            with ZipFile(cls.dispatch / entry["envelope"]) as archive:
                page = archive.read("review.html").decode()
            cls.scripts[entry["group"], entry["role"]] = page.split("<script>")[1].split("</script>")[0]

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.inbox, self.out = Path(tmp.name) / "inbox", Path(tmp.name) / "restored"
        self.inbox.mkdir()

    def test_swapped_reviewers_cannot_share_item_identifiers_or_leak_an_invalid_return(self):
        for group in d.GROUPS:
            def cards(role):
                data = self.scripts[group, role].split("const form=")[1].split(", votes=[]")[0]
                return json.loads(data)

            a, b = cards("A"), cards("B")
            other = {c["text"]: c["code"] for c in b["cards"]}
            self.assertCountEqual((c["text"] for c in a["cards"]), other)
            self.assertTrue({c["code"] for c in a["cards"]}.isdisjoint(other.values()))
            if group == "timing-01":
                # All choices are legitimate for the corresponding wording.
                votes = [dict(code=other[c["text"]], actions=c["choices"][:1]) for c in a["cards"]]
                value = dict(form=a, consent=True, votes=votes)
                (self.inbox / "private-marker.json").write_text(json.dumps(value), encoding="utf-8")
        capture = StringIO()
        with redirect_stdout(capture), redirect_stderr(capture), self.assertRaises(SystemExit):
            d.main(["restore", str(self.source), str(self.dispatch), str(self.inbox), str(self.out),
                    "--digest", self.digest])
        self.assertFalse(self.out.exists())
        for marker in (str(self.inbox), "private-marker", value["form"]["code"], votes[0]["code"],
                       votes[0]["actions"][0]):
            self.assertNotIn(marker, capture.getvalue())

    @unittest.skipUnless(shutil.which("node"), "optional interaction test requires Node")
    def test_reader_can_change_selection_and_preserve_skip_unclear_none_and_multiple(self):
        groups = ("timing-01", "members-01", "world-01")
        scripts = [self.scripts[g, "A"] for g in groups]
        run = subprocess.run([shutil.which("node"), "-e", _REVISE], input=json.dumps(scripts).encode(),
                             capture_output=True, timeout=10, check=True)
        returned = json.loads(run.stdout)
        for group, response in zip(groups, returned, strict=True):
            records = response["votes"]
            form = response["form"]
            self.assertEqual(len(records), len(form["cards"]))
            for i, row in enumerate(records):
                card = form["cards"][i]
                choices = card.get("choices") or [k for k, _ in form["options"]["actions"]]
                self.assertEqual(row["code"], card["code"])
                self.assertEqual(row["actions"], (None, "unknown", [], choices[:2])[i % 4])
            (self.inbox / (group + ".json")).write_text(json.dumps(response), encoding="utf-8")
        report = d.restore(self.source, self.dispatch, self.inbox, self.out, expected_digest=self.digest)
        self.assertEqual((report["restored"], report["complete_pairs"]), (3, 0))
        for group, response in zip(groups, returned, strict=True):
            records = json.loads((self.out / group / "A.json").read_bytes())["votes"]
            expected = response["votes"]
            if group == "timing-01":
                expected = [r["actions"] for r in expected]
            self.assertEqual(records, expected)
