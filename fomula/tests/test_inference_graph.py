import unittest
from inference_graph import dimension, _UNITS, search


class InferenceChecks(unittest.TestCase):
    def test_units(self):
        volt = dimension("V", _UNITS, True)
        length = dimension("m", _UNITS, True)
        self.assertEqual(dimension("v/d", {"v":volt,"d":length}), dimension("V/m", _UNITS, True))
        with self.assertRaises(ValueError):
            dimension("v+d", {"v":volt,"d":length})

    def test_pending_lexical_old_snapshot(self):
        data = dict(rows=[dict(id="r",paper="p",title="待定位",latex="x=y",page=1)],
                    papers={"p":{"sha":"sha"}},models=[],families=[dict(id="f",members=["r"])], knowledge=dict(topic_of={}))
        self.assertEqual(search(data, [], None, None, ["x"], 5, trust="approved")["lexical_count"], 0)
        result = search(data, [], None, None, ["x"], 5, include_unverified=True)
        self.assertIsNone(result["lexical_hits"][0]["topic"])
        self.assertFalse(result["conditional_paths"])


class TrustAndDiscovery(unittest.TestCase):
    def test_conflict_does_not_leak_through_alias_or_route(self):
        from trust import query_view
        graph = dict(anchors={"x":{"record":"bad"}},unavailable={},relations={"edge":dict(inputs=["x"],output="x")},
                     routes={"r":{"steps":["edge"]}},method_of={},unassigned=["f"],topic_of={},
                     leads=[],symbol_index={"definitions":{"J":["bad"]},"uses":{"J":["ok"]}})
        snapshot = dict(rows=[dict(id="bad",notes=["同页回执存在冲突"]),dict(id="ok")],
                        families=[dict(id="f", members=["bad","ok"])],knowledge=graph,
                        inference=dict(signatures={"s":{"record":"bad"}},claims={"c":{"premises":{"s":"hash"}}}))
        visible=query_view(snapshot)
        self.assertEqual(visible["families"][0]["members"],["ok"])
        self.assertFalse(visible["knowledge"]["routes"]["r"]["available"])
        self.assertFalse(visible["knowledge"]["symbol_index"]["definitions"])
        audit=query_view(snapshot,True)
        self.assertEqual(len(audit["rows"]),2)
        self.assertEqual(audit["inference"]["claims"],{})
        self.assertEqual(audit["inference"]["signatures"],{})

    def test_global_symbol_postings(self):
        from atlas.knowledge import quantity_leads, family_leads
        rows=[dict(id="p1",latex="J=1",paper="p",page=1), dict(id="p9",latex="V=J",paper="p",page=9),
              dict(id="q",latex="T=J^2",paper="q",page=20),
              dict(id="s",latex=r"\frac{dV}{dT}=J'",paper="s",page=7)]
        index=quantity_leads(rows)
        self.assertEqual(index["definitions"][r"\frac{dV}{dT}"],["s"])
        self.assertIn("J'",index["uses"])
        self.assertEqual({e["target"] for e in family_leads({"symbol_index":index},{"p1"})},{"p9","q"})


class StrictContext(unittest.TestCase):
    def test_neighbors_and_semantic_paths_obey_source_gate(self):
        def row(key, page, approved=True, conflict=False, paper="a"):
            return dict(id=key, paper=paper, title="寿命", latex="x=y", page=page,
                        scientific=approved, page_conflict=conflict)
        rows=[row("hit",4),row("near",6),row("far",7),row("dirty",4,False),
              row("conflict",3,True,True),row("other",4,paper="b")]
        data=dict(rows=rows, papers={p:{"sha":p} for p in ("a","b")},
                  families=[dict(id=r["id"],members=[r["id"]]) for r in rows],
                  knowledge={"topic_of":{}}, inference={"signatures":{"bad":dict(record="dirty",
                      domain="d",inputs=["x"],output="y",conditions=[])}})
        packet=search(data,[],None,None,["寿命"],1,record="hit",trust="approved")
        self.assertEqual([r["record"] for r in packet["lexical_hits"][0]["context"]],["near"])
        self.assertFalse(search(data,["x"],"y",None,[],0)["conditional_paths"])


class ExecutionBoundaries(unittest.TestCase):
    def test_ambiguous_alias_needs_scope_and_matching_input_level(self):
        levels = {"micro":"molecule", "macro":"device", "out":"device"}
        quantities = {q:dict(aliases=["g"] if q!="out" else [], entity_level=l)
                      for q,l in levels.items()}
        edge = dict(record="r", domain="d", output="out", inputs=["macro"], conditions=[],
                    math_binding={"passed":True}, entity_levels=levels.copy())
        graph = dict(signatures={"step":edge}, quantities=quantities,
                     alias_index={"g":[dict(quantity=q, entity_level=levels[q]) for q in ("micro","macro")]})
        data = dict(rows=[dict(id="r",paper="p",page=1,title="r",latex="g")],
                    papers={"p":{"sha":"p"}}, families=[dict(id="f",members=["r"])],
                    inference=graph, knowledge={"topic_of":{}})
        def paths(symbol):
            return search(data,[symbol],"out",None,[],0,trust="execute")["conditional_paths"]
        self.assertFalse(paths("g"))
        self.assertFalse(paths("g@molecule"))
        self.assertTrue(paths("g@device"))
        edge["entity_levels"]["macro"] = "molecule"
        self.assertFalse(paths("g@device"))

    def test_local_review_does_not_grant_execution(self):
        row = dict(id="r",paper="p",page=1,title="r",latex="x",page_review={"checked":True})
        data = dict(rows=[row],papers={"p":{"sha":"p"}},families=[dict(id="f",members=["r"])],
                    knowledge={"topic_of":{}})
        def count(mode):
            return search(data,[],None,None,["x"],0,trust=mode)["lexical_count"]
        self.assertEqual(count("candidate"), 1)
        self.assertEqual(count("execute"), 0)
        row["page_conflict"] = True
        self.assertEqual(count("candidate"), 0)
        self.assertEqual(count("discovery"), 1)

    def test_source_math_binding_rejects_changed_sign(self):
        import json
        import subprocess
        from pathlib import Path
        from inference_graph import research_python
        spec = dict(output="z", inputs=["x","y"], sympy_expr="x+y")
        args = dict(spec=spec, aliases={q:q for q in ("x","y","z")},
                    dimensions={q:"s" for q in ("x","y","z")})
        requests = {k:dict(args,latex=tex) for k,tex in
                    [("ok","z=x+y"),("wrong","z=x-y"),("unknown","z=f(x)+y")]}
        result = json.loads(subprocess.check_output(
            [research_python(),Path(__file__).absolute().parents[1]/"atlas/math_binding.py"],
            input=json.dumps(requests).encode()))
        self.assertTrue(result["ok"]["passed"])
        metrics = result["ok"]["diagnostics"]
        self.assertEqual(metrics["pi_basis"], ["y/x", "z/x"])
        self.assertEqual(metrics["pi_equation"], "Pi2 = Pi1 + 1")
        self.assertEqual(metrics["log_elasticity"]["x"], "x/(x + y)")
        self.assertNotIn("diagnostics",result["wrong"])
        self.assertFalse(result["wrong"]["passed"])
        self.assertFalse(result["unknown"]["passed"])
