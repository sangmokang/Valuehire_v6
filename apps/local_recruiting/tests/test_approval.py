import unittest, json
from approvals import reconcile
from test_engine import job
from engine import evaluate
import sqlite3


class ApprovalTest(unittest.TestCase):
    def setUp(self):
        db = sqlite3.connect(":memory:")
        db.executescript(
            "create table jobs(cid,pid,status);create table history(cid,pid,event); create table densities(cid,score,source,version,calculated_at)"
        )
        self.result = evaluate(job(), "", db, "mock")
        db.close()
        self.text = "실서비스 Kubernetes 직접 운영\n컴퓨터공학 학사\n알고리즘 연구\n독립적으로 제품 출시\n장기 프로젝트 유지"
        parts = self.text.splitlines()
        self.result["verified_evidence"] = [
            dict(id=str(i), quote=x, offset=self.text.index(x), kind="verified")
            for i, x in enumerate(parts)
        ]
        self.approval = dict(
            source_key="k",
            human_approved=True,
            reviewer="reviewer",
            date="2026-12-16",
            requirements={
                "MUST-001": dict(
                    status="CONFIRMED", evidence=["0"], reason="production"
                )
            },
            credits={
                name: dict(points=points, evidence=str(i + 1), reason=name)
                for i, (name, points) in enumerate(
                    [
                        ("related_degree", 16),
                        ("research", 4),
                        ("delivery", 10),
                        ("continuity", 10),
                    ]
                )
            },
        )

    def test_priority_never_auto(self):
        reconcile(self.result, self.approval, "k", self.text)
        self.assertEqual(self.result["confirmed_score"], 76)
        self.assertEqual(self.result["review_status"], "PRIORITY")
        self.assertTrue(self.result["human_review_required"])

    def test_duplicate(self):
        self.approval["credits"]["delivery"]["evidence"] = "0"
        with self.assertRaises(ValueError):
            reconcile(self.result, self.approval, "k", self.text)

    def test_unapproved(self):
        self.approval["human_approved"] = False
        with self.assertRaises(ValueError):
            reconcile(self.result, self.approval, "k", self.text)
