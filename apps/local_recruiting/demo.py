"""Build a fully isolated synthetic smoke test without network or private inputs."""

import json, tempfile
from pathlib import Path
from unittest.mock import patch
import engine, review, queue_jobs


def run():
    with tempfile.TemporaryDirectory() as tmp:
        queue_jobs.STATE = Path(tmp)
        db = queue_jobs.connect()
        rule = dict(
            id="MUST-001",
            text="Production Kubernetes 환경 운영 경험",
            minimum_months=None,
            logic="AND",
            alternatives=[],
        )
        role = dict(
            mandatory=[rule],
            preferred=[],
            keywords=["kubernetes|k8s|eks"],
            feedback=None,
        )
        job = dict(
            pid="demo",
            cid="synthetic",
            role=json.dumps(dict(meta=dict(version="demo"), content=role)),
        )
        raw = "2024.01~2024.09 프로젝트에서 실서비스 Kubernetes 운영을 직접 담당했다"
        with (
            patch.object(engine, "ask", return_value=[1]),
            patch.object(engine, "examples", return_value=[]),
        ):
            r = engine.evaluate(job, raw, db, "synthetic-stub")
        review.refine(r, role, raw)
        db.close()
        print(json.dumps(r, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    run()
