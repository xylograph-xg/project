import hashlib
import unittest
from copy import deepcopy

from atlas.knowledge import check_topics, family_leads, indexed_symbols, make_knowledge
from families import notation
from study import packet


class LearningGraph(unittest.TestCase):
    def test_cycle_and_unknown_prerequisite(self):
        for prereqs in (["a"], ["missing"]):
            with self.assertRaises(ValueError):
                check_topics([dict(id="a", prerequisites=prereqs)])

    def test_qualified_quantity(self):
        symbols = indexed_symbols(notation(r"a_{ij}+k_{nr}+k_r^S+k_r(T)+k_{r0}"))
        self.assertIn(tuple(notation(r"k_{nr}")), symbols)
        self.assertNotIn(tuple(notation(r"k_r")), symbols)
        bound = indexed_symbols(notation(r"\sum_{i=1}^N i x_i + J"))
        self.assertNotIn(("i",), bound)
        self.assertTrue({("N",), ("J",), tuple(notation("x_i"))} <= bound)

    def test_missing_ambiguous_and_reordered_sources(self):
        rows = [dict(id="a", paper="p", latex="J_i=a", page=1), dict(id="b",paper="p",latex="q=J_i",page=2)]
        groups = [dict(id="first",title="1",members=["a"]),dict(id="second",title="2",members=["b"])]
        data = dict(rows=rows, models=[], families=groups, papers={"p":{"sha":"sha"}})
        anchors = {r["id"]:dict(paper="p", page=r["page"], pdf_sha256="sha",
                    latex_sha256=hashlib.sha256(r["latex"].encode()).hexdigest()) for r in rows}
        plan = dict(anchors=anchors, relations=[dict(id="link", inputs=["a"], output="b")],
                    routes=[dict(id="route",steps=["link"])])
        def build(d):
            return make_knowledge(d, [dict(id="topic",prerequisites=[])], {"topic":["first"]}, plan, [])
        with self.assertRaisesRegex(ValueError, "失效公式组"):
            make_knowledge(data, [dict(id="topic", prerequisites=[])], {"topic":["gone"]}, plan, [])
        graph = build(data)
        self.assertTrue(graph["routes"]["route"]["available"])
        self.assertEqual(graph["unassigned"],["second"])
        self.assertEqual(family_leads(graph, {"a"}),[dict(source="a",target="b",symbol="J_i")])
        for changed in ("missing","pdf","ambiguous","reordered"):
            d = deepcopy(data)
            if changed == "missing":
                d["rows"][0]["latex"] = "J_i=b"
            elif changed == "pdf":
                d["papers"]["p"]["sha"] = "new"
            elif changed == "ambiguous":
                d["rows"].append(dict(d["rows"][0],id="duplicate"))
                d["families"][0]["members"].append("duplicate")
            else:
                d["rows"].reverse()
            graph = build(d)
            d["knowledge"] = graph
            result = packet(d,"route","route")
            self.assertEqual(result["route"]["available"],changed=="reordered")
            graph["topic_of"]["second"] = "topic"
            self.assertEqual(packet(d, "topic", "topic")["routes"], [] if changed=="pdf" else ["route"])
            self.assertEqual(packet(d, "topic", "topic")["unavailable_routes"],
                             ["route"] if changed in ("missing", "ambiguous") else [])
            self.assertEqual(packet(d, "pending", "first")["unassigned"], [])
            self.assertEqual([f["family"]["id"] for f in packet(d, "pending", "second")["unassigned"]], ["second"])
            if changed=="reordered":
                self.assertEqual(set(result["sources"]),{"a","b"})
            else:
                self.assertIn("a", result["unavailable"])


if __name__ == "__main__":
    unittest.main()
