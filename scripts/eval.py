"""Run the eval harness on the 300 sample conversations: python scripts/eval.py [--limit N] [--show-failures]"""
import argparse
import asyncio
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app.evaluation import run_eval  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--samples", default="data/sample_conversations.jsonl")
ap.add_argument("--limit", type=int)
ap.add_argument("--show-failures", action="store_true")
ap.add_argument("--out", default="eval_report.json")
a = ap.parse_args()
rep = asyncio.run(run_eval(a.samples, limit=a.limit))
fails = rep.pop("failures")
print(json.dumps(rep, indent=2, ensure_ascii=False))
print(f"failures: {len(fails)}")
if a.show_failures:
    for f in fails[:25]:
        print(json.dumps(f, ensure_ascii=False))
json.dump({**rep, "failures": fails}, open(a.out, "w"), ensure_ascii=False, indent=2)
