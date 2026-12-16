import unittest, tempfile, json, sqlite3, contextlib, io
from pathlib import Path
from unittest.mock import patch
import queue_jobs
from local import fingerprint


class TestCache(unittest.TestCase):
    def test_selective_invalidation(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(queue_jobs, "STATE", Path(tmp)),
            patch.object(queue_jobs, "models", return_value={"model": "test"}),
            patch.object(
                queue_jobs,
                "shortlist",
                side_effect=lambda roles: (
                    (r, [("anon", "src")], 1, []) for r in roles
                ),
            ),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            folder = Path(tmp) / "knowledge/position_playbooks"
            folder.mkdir(parents=True)

            def put(pid, feedback):
                data = dict(
                    position_id=pid,
                    keywords=["python"],
                    state="가능",
                    feedback=feedback,
                )
                (folder / (pid + ".json")).write_text(
                    json.dumps(
                        dict(
                            content=data,
                            meta=dict(valid_until=None, version=fingerprint(data)),
                        )
                    )
                )

            db = sqlite3.connect(Path(tmp) / "search.sqlite")
            db.executescript(
                "create table profiles(k,hash);insert into profiles values('anon','digest')"
            )
            db.close()
            put("a", "original")
            put("b", "original")
            queue_jobs.plan()
            db = queue_jobs.connect()
            with db:
                db.execute("update jobs set status='done'")
            queue_jobs.plan()
            self.assertEqual(
                db.execute("select count(*) from jobs where status='done'").fetchone()[
                    0
                ],
                2,
            )
            put("a", "feedback changed")
            queue_jobs.plan()
            self.assertEqual(
                [
                    tuple(r)
                    for r in db.execute(
                        "select pid,status from jobs where status!='stale' order by pid"
                    )
                ],
                [("a", "queued"), ("b", "done")],
            )
            db.close()
