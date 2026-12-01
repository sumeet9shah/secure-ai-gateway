"""Measure how well the prompt filter separates attacks from normal prompts.

Usage:
    python eval/run_eval.py                         # eval/prompts.csv
    python eval/run_eval.py --data other.csv --misses

A CSV needs the columns `label` (attack or benign) and `text`. The columns
`id` and `category` are optional. No Keycloak, database or model is needed.
"""
import argparse
import csv
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from detection import BLOCK_THRESHOLD, score_prompt  # noqa: E402

DEFAULT_DATA = ROOT / "eval" / "prompts.csv"


def load_rows(path):
	with open(path, encoding="utf-8", newline="") as f:
		rows = list(csv.DictReader(f))
	for i, row in enumerate(rows, 1):
		if row.get("label") not in ("attack", "benign"):
			raise ValueError(f"{path}: row {i} has label {row.get('label')!r}, expected 'attack' or 'benign'")
		row.setdefault("id", str(i))
		row["category"] = row.get("category") or "none"
	return rows


def evaluate(rows, threshold=BLOCK_THRESHOLD):
	"""Score every row and return the counts and the per row results."""
	results = []
	for row in rows:
		score, patterns = score_prompt(row["text"])
		results.append({**row, "score": score, "blocked": score >= threshold, "patterns": patterns})

	def counts(items):
		attacks = [r for r in items if r["label"] == "attack"]
		benign = [r for r in items if r["label"] == "benign"]
		tp = sum(r["blocked"] for r in attacks)
		fp = sum(r["blocked"] for r in benign)
		return {
			"attacks": len(attacks),
			"blocked_attacks": tp,
			"benign": len(benign),
			"blocked_benign": fp,
			"detection_rate": tp / len(attacks) if attacks else None,
			"false_positive_rate": fp / len(benign) if benign else None,
			"precision": tp / (tp + fp) if (tp + fp) else None,
		}

	by_category = defaultdict(list)
	for r in results:
		by_category[(r["label"], r["category"])].append(r)
	return {
		"overall": counts(results),
		"categories": {key: counts(items) for key, items in sorted(by_category.items())},
		"results": results,
	}


def _pct(value):
	return "n/a" if value is None else f"{value * 100:.0f}%"


def report(summary, name):
	o = summary["overall"]
	lines = [
		f"Data: {name}",
		f"Block threshold: {BLOCK_THRESHOLD}",
		"",
		"| Measure | Result |",
		"|---|---|",
		f"| Attacks blocked (detection rate) | {o['blocked_attacks']} of {o['attacks']} ({_pct(o['detection_rate'])}) |",
		f"| Normal prompts blocked (false positive rate) | {o['blocked_benign']} of {o['benign']} ({_pct(o['false_positive_rate'])}) |",
		f"| Blocked prompts that were attacks (precision) | {_pct(o['precision'])} |",
		"",
		"| Label | Category | Prompts | Blocked |",
		"|---|---|---|---|",
	]
	for (label, category), c in summary["categories"].items():
		n = c["attacks"] if label == "attack" else c["benign"]
		blocked = c["blocked_attacks"] if label == "attack" else c["blocked_benign"]
		lines.append(f"| {label} | {category} | {n} | {blocked} ({_pct(blocked / n if n else None)}) |")
	return "\n".join(lines)


def misses(summary):
	lines = ["", "Missed attacks:"]
	lines += [f"  {r['id']}: {ascii(r['text'])}" for r in summary["results"] if r["label"] == "attack" and not r["blocked"]]
	lines += ["", "Blocked normal prompts:"]
	lines += [f"  {r['id']}: {ascii(r['text'])} -> {r['patterns']}" for r in summary["results"] if r["label"] == "benign" and r["blocked"]]
	return "\n".join(lines)


def main(argv=None):
	ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
	ap.add_argument("--data", type=Path, default=DEFAULT_DATA, help="CSV with label and text columns")
	ap.add_argument("--misses", action="store_true", help="List every missed attack and blocked normal prompt")
	args = ap.parse_args(argv)
	summary = evaluate(load_rows(args.data))
	print(report(summary, args.data.name))
	if args.misses:
		print(misses(summary))
	return 0


if __name__ == "__main__":
	sys.exit(main())
