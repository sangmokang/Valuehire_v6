"""Local, offline adaptation of multi_position_sourcing/embed.py (signed SHA1 buckets)."""

import re, sqlite3, hashlib
from collections import Counter
import numpy as np
from local import STATE

TOKEN = re.compile(r"[a-z][a-z0-9+.#-]{1,30}|[가-힣]{2,18}")


def terms(s):
    return TOKEN.findall(s.lower())


def vector(words):
    idx = np.zeros(256, dtype=np.float32)
    for term in set(words):
        k = int.from_bytes(hashlib.sha1(term.encode()).digest()[-2:], "big")
        idx[k % 256] += 1 if k & 256 == 0 else -1
    return idx / (np.linalg.norm(idx) or 1)


def source():
    return sqlite3.connect(
        (STATE / "inputs/snapshot.sqlite").as_uri() + "?mode=ro", uri=True
    )


def build():
    db = sqlite3.connect(STATE / "search.sqlite")
    db.executescript(
        "create table if not exists profiles(k text primary key,src text,ts text,hash text,v blob);create virtual table if not exists tokens using fts5(words);"
    )
    origin = source()
    rows = origin.execute(
        "select identity_hash,id,ts,body from captures order by ts desc,id desc"
    )
    seen = set()
    for k, src, ts, s in rows:
        if k in seen:
            continue
        seen.add(k)
        h = hashlib.sha256(s.encode()).hexdigest()
        old = db.execute("select rowid,hash from profiles where k=?", (k,)).fetchone()
        if old and old[1] == h:
            continue
        if old:
            db.execute("delete from tokens where rowid=?", (old[0],))
        words = terms(s)
        pos = db.execute(
            "insert or replace into profiles values(?,?,?,?,?)",
            (k, src, ts, h, vector(words).tobytes()),
        ).lastrowid
        db.execute(
            "insert into tokens(rowid,words) values(?,?)", (pos, " ".join(words))
        )
        if len(seen) % 2000 == 0:
            db.commit()
            print(len(seen), flush=True)
    db.commit()
    origin.close()
    db.close()
    print("unique", len(seen))


def shortlist(roles, limit=7):
    db = sqlite3.connect((STATE / "search.sqlite").as_uri() + "?mode=ro", uri=True)
    data = db.execute("select rowid,k,src,v from profiles order by rowid").fetchall()
    vectors = np.frombuffer(b"".join(r[3] for r in data), dtype=np.float32).reshape(
        -1, 256
    )
    lookup = {r[0]: i for i, r in enumerate(data)}
    if not data:
        raise ValueError("empty snapshot")
    result = {}
    for role in roles:
        keys = role["keywords"]
        if not keys:
            continue
        words = sorted(set(terms(" ".join(keys))))
        if not words:
            raise ValueError("empty role query")
        query = " OR ".join('"' + w + '"' for w in words)
        matches = db.execute(
            "select rowid from tokens where tokens match ? order by rank limit 250",
            (query,),
        )
        sparse = {
            lookup[p]: 1 / (25 + i) for i, (p,) in enumerate(matches) if p in lookup
        }
        cosine = vectors @ vector(words)
        dense = np.argsort(-cosine)[:250]
        pool = Counter(sparse)
        for i, p in enumerate(dense):
            pool[int(p)] += 1 / (25 + i)

        def rerank(item):
            i, weight = item
            body = db.execute(
                "select words from tokens where rowid=?", (data[i][0],)
            ).fetchone()[0]
            hits = sum(any(t in body for t in alts.split("|")) for alts in keys)
            return weight + 0.12 * hits / max(len(keys), 1)

        ranked = sorted(pool.items(), key=rerank, reverse=True)
        result[role["position_id"]] = [data[i][1:3] for i, w in ranked[:limit]]
        # Sample the tail as well as rows outside both top-k sets.
        seed = np.random.default_rng(
            int.from_bytes(
                hashlib.sha256(role["position_id"].encode()).digest()[:8], "big"
            )
        )
        outside = seed.choice(len(data), min(len(data), 40), replace=False)
        audit = [data[i][1] for i, _ in ranked[limit : limit + 5]]
        audit.extend(
            [data[i][1] for i in outside if int(i) not in pool][: 10 - len(audit)]
        )
        yield role, result[role["position_id"]], len(sparse), audit

    db.close()


if __name__ == "__main__":
    build()
