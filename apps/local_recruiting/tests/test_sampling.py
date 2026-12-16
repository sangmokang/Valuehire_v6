import sqlite3, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import indexer


class Sampling(unittest.TestCase):
    def test_tail_and_distinct_outside_samples(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(indexer, "STATE", Path(tmp)),
        ):
            db = sqlite3.connect(Path(tmp) / "search.sqlite")
            db.executescript(
                "create table profiles(k,src,v); create virtual table tokens using fts5(words);"
            )
            for i in range(600):
                t = "python" if i < 25 else "finance"
                db.execute(
                    "insert into profiles values(?,?,?)",
                    (str(i), i, indexer.vector([t]).tobytes()),
                )
                db.execute("insert into tokens(words) values(?)", (t,))
            db.commit()
            db.close()
            roles = [dict(position_id=x, keywords=["python"]) for x in ["one", "two"]]
            a, b = list(indexer.shortlist(roles))
            self.assertEqual(len(a[3]), 10)
            self.assertFalse(set(k for k, s in a[1]).intersection(a[3]))
            self.assertNotEqual(a[3], b[3])
            self.assertEqual(a[3], list(indexer.shortlist(roles))[0][3])
