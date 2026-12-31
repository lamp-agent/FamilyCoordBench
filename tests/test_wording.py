"""Independent counts and controls for the exploratory voice interaction."""
from pathlib import Path
import unittest
from unittest.mock import patch

from familycoordbench.analysis import wording
from familycoordbench.world.studies import _r, Summary, design
from familycoordbench.records import read_log


class VoiceInteractions(unittest.TestCase):
    def test_direction_from_integer_counts(self):
        root = Path(__file__).resolve().parents[1] / "results" / "world-language"
        rows = list(read_log(root/"household-means.jsonl.gz"))
        data = wording.explore(rows)
        self.assertEqual(len(data), 40)
        rates = {(r["home"],r["case"][-2:],r["arm"]):round(7*r["clean"]) for r in rows}
        for row in data:
            self.assertLessEqual(row["sign_p"], row["holm_p"])
            self.assertGreater(row["sign_p"], 0)
            if row["voice"] != "interaction":
                continue
            differences = []
            for seed in wording.seeds(row["split"]):
                def n(arm):
                    return rates[seed,row["language"],arm]
                differences.append((n("qwen05_strict")-n("qwen05_loose")) -
                                   (n("qwen3b_strict")-n("qwen3b_loose")))
            self.assertEqual((row["wins"],row["ties"],row["losses"]),
                             tuple(sum(f(v) for v in differences) for f in (
                                 lambda v:v>0,lambda v:v==0,lambda v:v<0)))
            self.assertAlmostEqual(row["mean"],sum(differences)/(7*len(differences)))
        study = Summary("language")
        study.rows = rows
        result, = [r for r in study.comparisons()["dev"] if r["a"] == "qwen3b_strict"
                   and r["metric"] == "complete"]
        self.assertEqual((result["wins"],result["ties"],result["losses"]), (3,32,45))
        self.assertAlmostEqual(result["sign_p"], 1.312585595769633e-10, delta=1e-20)

    def test_invalid_means_rejected(self):
        spec = next(iter(design("language")))
        source = dict(home=spec["home"],split="dev" if spec["home"] in wording.seeds("dev") else "transfer",
                      arm=spec["arm"],case="7-None-zh",clean=0,complete=0,denied=0)
        with patch.object(wording, "design", return_value=[spec]):
            for changed in ({"clean":1},{"complete":-1},{"clean":.5},{"denied":-1},{"denied":30}):
                with self.assertRaises(ValueError):
                    wording.explore([dict(source, **changed)])
        self.assertGreater(_r(2**-99), 0)
