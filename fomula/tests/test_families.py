import unittest

from families import make_families, signature, source_key


class FormulaFamilies(unittest.TestCase):
    def test_consistent_index_renaming(self):
        for a,b in [(r"A_{ij}=x_i y_j",r"A_{kl}=x_k y_l"),
                    (r"q=\sum_{i=1}^n x_{i}",r"q=\sum_{j=1}^{n}x_j"),
                    (r"z_i=\frac{x_i}{y_i}",r"z_{j}=\frac{x_{j}}{y_j},")]:
            with self.subTest(a=a):
                self.assertEqual(signature(a)[0], signature(b)[0])

    def test_protected_differences(self):
        for a,b in [(r"A_{ii}=0",r"A_{ij}=0"), (r"I_r=x",r"I_{nr}=x"),
                    (r"S_1=x",r"S_2=x"), (r"x_i=i",r"x_j=i"),
                    (r"x_i+x_j=0",r"x_i-x_j=0"), (r"a=b",r"a\approx b"),
                    (r"a=\sum_i x_i+y_i",r"a=\sum_j x_j+y_j"),
                    (r"x=a\mu b",r"x=a\mub"), (r"x=\text{a b}",r"x=\text{ab}"),
                    (r"x=\mathbf{E}",r"x=E"), (r"x_i=2y_i",r"x_j=y_j")]:
            with self.subTest(a=a):
                self.assertNotEqual(signature(a)[0], signature(b)[0])

    def test_same_notation_distinct_mechanisms(self):
        rows = [dict(id=title, paper="p", latex="x=y", title=title) for title in ("Förster", "Dexter")]
        group, = make_families(rows, [], {"p": {"sha": "v1"}}, [])
        self.assertEqual(set(group["members"]), {"Förster", "Dexter"})
        self.assertIn("多个物理主题", group["title"])
        stale = dict(sources=[dict(paper="p", pdf_sha256="v0", latex_sha256="old")])
        with self.assertRaisesRegex(ValueError, "未命中"):
            make_families(rows, [], {"p": {"sha": "v1"}}, [stale])

    def test_rule_does_not_approve_unlisted_transcription_of_model(self):
        model = dict(key="model", paper="p", citation={"sha":"s"}, latex="a=b", title="yield")
        row = dict(id="row", paper="p", latex="a = b", title="yield")
        def ref(formula):
            paper, sha, latex = source_key("p", "s", formula)
            return dict(paper=paper, pdf_sha256=sha, latex_sha256=latex)
        rule = dict(key="yield", reason="known", title="yield", sources=[ref(model["latex"])])
        with self.assertRaisesRegex(ValueError, "未声明成员"):
            make_families([row], [model], {"p":{"sha":"s"}}, [rule])
        rule["sources"].append(ref(row["latex"]))
        family, = make_families([row], [model], {"p":{"sha":"s"}}, [rule])
        self.assertCountEqual(family["members"], ["row", "model"])
        with self.assertRaisesRegex(ValueError, "重复引用"):
            make_families([row], [model], {"p":{"sha":"s"}}, [rule, rule])
        other = dict(rule, key="other", sources=[rule["sources"].pop()])
        with self.assertRaisesRegex(ValueError, "不兼容"):
            make_families([row], [model], {"p":{"sha":"s"}}, [rule, other])

    def test_cross_paper_identity_and_conflict(self):
        papers = {pid:{"sha":pid} for pid in ("a","b","c","d")}
        rows = [dict(id=pid,paper=pid,title=topic,latex="y_"+idx+"=2x_"+idx,variables=fields)
                for pid,idx,topic,fields in [
                    ("a","i","phase response",{"x_i":"input (V)","y_i":"output (V)"}),
                    ("b","j","phase response",{"x_j":"input (V)","y_j":"output (V)"}),
                    ("c","j","voltage gain",{"x_j":"input (V)","y_j":"output (V)"}),
                    ("d","j","phase response",{"x_j":"input (A)","y_j":"output (A)"})]]
        groups = make_families(rows, [], papers, [])
        original, = make_families(rows[:1], [], papers, [])
        merged, = make_families(rows[1::-1], [], papers, [], pinned_ids={original["id"]})
        self.assertEqual(merged["id"], original["id"])
        self.assertCountEqual(merged["members"], ["a", "b"])
        self.assertEqual({frozenset(g["members"]) for g in groups},
                         {frozenset(("a","b")),frozenset("c"),frozenset("d")})


if __name__ == "__main__":
    unittest.main()
