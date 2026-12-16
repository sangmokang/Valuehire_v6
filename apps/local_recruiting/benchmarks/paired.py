"""Offline, matched evaluation against a frozen historical single-prompt run."""

import sys, csv, time, json
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from local import STATE, LARGE, SMALL, ask, models, lock_down


def metrics(pairs):
    tp = sum(a and b for a, b in pairs)
    return dict(
        n=len(pairs),
        hits=tp,
        selected=sum(a for a, b in pairs),
        positive=sum(b for a, b in pairs),
        precision=tp / sum(a for a, b in pairs) if any(a for a, b in pairs) else None,
        recall=tp / sum(b for a, b in pairs) if any(b for a, b in pairs) else None,
        accuracy=sum(a == b for a, b in pairs) / len(pairs) if pairs else None,
    )


def main(folder):
    lock_down()
    sys.path.insert(0, str(folder))
    import run as frozen

    refs = list(csv.DictReader((folder / "comparison.csv").open()))
    audits = {
        int(r["case"]): int(r["review"])
        for r in csv.DictReader((folder / "blind_checks.csv").open())
    }
    assert len(refs) == len(frozen.cases) == 100
    identity = models()
    for model, ctx, batch, count, thinking in [
        (LARGE, 4096, 256, 100, False),
        (SMALL, 4096, 256, 100, False),
        (LARGE, 2048, 128, 12, False),
        (LARGE, 4096, 256, 4, True),
    ]:
        label = f"{model.split(':')[1]}-{ctx}-{thinking}"
        out = STATE / (label + ".jsonl")
        rows = (
            [json.loads(s) for s in out.read_text().splitlines()]
            if out.exists()
            else []
        )
        for i, (ref, src) in enumerate(zip(refs[:count], frozen.cases), 1):
            e = frozen.get_text(src)
            assert frozen.digest(e) == ref["input_hash"]
            if i <= len(rows):
                assert rows[i - 1]["input"] == ref["input_hash"]
                continue
            ss = frozen.passages(e)[:4]
            start = time.monotonic()
            try:
                idx, kind = ask(
                    "evidence_extractor",
                    dict(enumerate(ss, 1)),
                    dict(
                        type="array",
                        items=dict(type="integer", enum=[0, 1, 2, 3, 4]),
                        minItems=2,
                        maxItems=2,
                    ),
                    model,
                    ctx,
                    thinking,
                    batch,
                )
                ok = 0 <= idx <= len(ss) and kind <= 3
            except ValueError:
                idx = kind = 0
                ok = False
            q = ss[idx - 1] if ok and idx else ""
            core = frozen.target.search(q) or (
                frozen.robot.search(q) and frozen.method.search(q)
            )
            choose = bool(core and (kind >= 2 or frozen.action.search(q)))
            row = dict(
                case=i,
                input=ref["input_hash"],
                seconds=round(time.monotonic() - start, 4),
                valid=ok,
                selected=choose,
                baseline=int(ref["strict_score"]) >= 70,
                reference=int(ref["historical"]) >= 70,
                audit=audits.get(i),
                quote_exact=bool(q and q in e),
                quote_selected=bool(q),
            )
            with out.open("a") as f:
                print(json.dumps(row), file=f)
            rows.append(row)
            if i % 20 == 0:
                print(label, i, flush=True)
        summary = dict(
            model=identity[model],
            seconds=sum(r["seconds"] for r in rows),
            valid=sum(r["valid"] for r in rows),
            nonverbatim=sum(r["quote_selected"] and not r["quote_exact"] for r in rows),
            metrics={
                a + "_" + b: metrics([(r[a], bool(r[b])) for r in rows if r[b] != None])
                for a in ("selected", "baseline")
                for b in ("audit", "reference")
            },
        )
        (STATE / (label + ".json")).write_text(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
