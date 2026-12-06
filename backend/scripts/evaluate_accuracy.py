"""
Reproducible AI Receipt Extraction Accuracy Benchmark CLI.

Compares Baseline (v1) vs Improved Prompt + Date Normalization (v2) across the
10 annotated receipt images in backend/benchmark/receipts/ (R01.png .. R10.png).

Usage:
    python scripts/evaluate_accuracy.py --mode offline
    python scripts/evaluate_accuracy.py --mode live
    python scripts/evaluate_accuracy.py --mode offline --json
"""
import argparse
import json
import os
import sys

# Ensure backend/ is on sys.path when run from any working directory
BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app.ai_evaluator import compare_v1_vs_v2


def print_report(report: dict) -> None:
    v1 = report["v1"]
    v2 = report["v2"]
    deltas = report["delta_pct"]
    n = v2["total_receipts"]

    print(f"\n=== ExpenseFlow AI Receipt Extraction Benchmark ({report['mode'].upper()} mode, {n} receipts) ===")
    print(f"{'Field':<12} {'Baseline (v1)':<18} {'Improved (v2)':<18} {'Delta':<10}")
    print("-" * 60)
    for field in ("amount", "date", "vendor", "category"):
        c1, p1 = v1["correct_counts"][field], v1["accuracy_pct"][field]
        c2, p2 = v2["correct_counts"][field], v2["accuracy_pct"][field]
        d = deltas[field]
        sign = "+" if d >= 0 else ""
        print(f"{field.capitalize():<12} {c1}/{n} ({p1:.0f}%){'':<7} {c2}/{n} ({p2:.0f}%){'':<7} {sign}{d:.0f}%")

    print("-" * 60)
    print(f"Schema-valid responses: v1={v1['schema_valid_count']}/{n}, v2={v2['schema_valid_count']}/{n}\n")

    print("Per-Receipt v2 Results:")
    for row in v2["rows"]:
        flags = (
            f"amount={'OK' if row['amount_match'] else 'MISS'}, "
            f"date={'OK' if row['date_match'] else 'MISS'}, "
            f"vendor={'OK' if row['vendor_match'] else 'MISS'}, "
            f"cat={'OK' if row['category_match'] else 'MISS'}"
        )
        err_note = f" error={row['error']}" if row.get("error") else ""
        print(f"  {row['receipt_id']}: [{row['ai_status']}] {flags} (low_conf={row['low_confidence_fields']}){err_note}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate AI receipt extraction accuracy (v1 vs v2)")
    parser.add_argument("--mode", choices=["offline", "live"], default="offline")
    parser.add_argument("--json", action="store_true", help="Output JSON report")
    args = parser.parse_args()

    report = compare_v1_vs_v2(mode=args.mode)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print_report(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
