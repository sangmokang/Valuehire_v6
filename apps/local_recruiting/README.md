# Local recruiting review

This project runs in shadow mode. It produces evidence for internal review. Every result requires a human reviewer. No sending, rejection or hiring actions are available.

## Start with synthetic data

Use Python 3.14 on macOS in this directory. Install dependencies once, before offline work.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m unittest discover -s tests
.venv/bin/python demo.py
```

The demo stubs the inference boundary. The live worker expects installed local Ollama models qwen3:1.7b and qwen2.5-coder:0.5b at 127.0.0.1 port 11434. No API key is required. The launch agent starts at user login and requires a running local Ollama service. Use a machine with encrypted storage.

## Prepare the private workspace

Keep source documents, identifiers, quotes, weights under review and case records outside the checkout. The state directory is ~/.vh-data/recruiting-v2. Use restricted file permissions. Acquisition and evaluation are separate processes.

1. In a trusted ingestion environment, use existing read-only exports. The optional audit_import.py adapter uses the installed legacy GET adapter selected via VC_LEGACY_ROOT and a configuration file via VC_SOURCE_CONFIG. It expects NEXT_PUBLIC_SUPABASE_URL, VC_READ_ONLY_KEY and CLICKUP_POSITIONS_LIST_ID, CLICKUP_API_TOKEN for the relevant manual import. Run audit_import.py profiles and audit_import.py positions separately. Use a fresh snapshot for a refresh. The cursor resumes interrupted acquisition, and does not detect updates to earlier IDs.
2. Prepare inputs/sheet.json from the reviewed position register using the fields in build_pack.py. Each row contains position_id, company, title, role, state, keywords, source, updated, sheet, must, preferred, or and feedback. Only rows marked 가능 with retrieval terms enter shadow review. Missing fields must remain explicitly unknown. Never infer approval from a source link.
3. From the local virtual environment run python build_pack.py, python indexer.py and python queue_jobs.py. The position import expects inputs/positions.json. Inspect the count of eligible roles. Run python history.py PATH_TO_READ_ONLY_HISTORY for the approved archive-contact extract.
4. Use ./start.sh, ./status.sh and ./stop.sh for this LaunchAgent. Use python worker.py --once for a foreground drain with the service stopped. Only one worker can acquire the lock. Replan after data changes. On shutdown the job in progress remains recoverable. Keep the queue database private.
5. Run python review.py to refresh the consultant queue after human verification. A private approvals/KEY.json must be bound to the result key, named reviewer, date and human_approved flag. See tests/test_approval.py for the shape. Restrict write access to the reviewer. The importer does not authenticate reviewers cryptographically.
6. Run python report.py to verify quotes and scores against the source snapshot. Read the private TEACHER_REVIEW_QUEUE.md for outstanding checks. The service only drains queued jobs. No remote polling or model downloads are scheduled.

The local paired benchmark needs an existing, trusted historical evaluation checkout and its frozen sample files. Run python benchmarks/paired.py TRUSTED_HOLDOUT_DIRECTORY only against audited local code. It imports the historical sampler and verifies hashes. The public checkout intentionally contains no candidate fixture or operational source registry.
