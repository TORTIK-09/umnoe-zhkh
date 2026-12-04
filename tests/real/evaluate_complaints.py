"""Measure the automatic classifier against a separate manual CSV (no manual overrides)."""
import argparse
import csv
from collections import Counter
from pathlib import Path

from domovoy.real import base
from domovoy.real.complaint_results import complaint_status, evidence_key


def evaluate(appeals, labels):
    matrix = Counter()
    seen = set()
    for row in labels:
        appeal_id = int(row["appeal_id"])
        if appeal_id in seen:
            raise ValueError(f"Повторный ID: {appeal_id}")
        seen.add(appeal_id)
        appeal = appeals.loc[appeal_id]
        if row.get("sha256") and evidence_key(appeal.description, appeal.answer) != row["sha256"]:
            raise ValueError(f"Исходные тексты изменились: {appeal_id}")
        expected = row["verdict"]
        if expected in ("no_result", "no_answer"):
            expected = "unknown"
        if expected not in ("unknown", "done", "refused", "unfulfilled"):
            raise ValueError(f"Неизвестная метка: {expected}")
        matrix[expected, complaint_status(appeal.description, appeal.answer)] += 1
    return matrix


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("labels", type=Path)
    parser.add_argument("--datasets", type=Path, default=base.DATASETS)
    args = parser.parse_args()
    appeals = base.load_appeals(args.datasets)[0].set_index("appeal_id")
    with args.labels.open(encoding="utf-8-sig", newline="") as file:
        matrix = evaluate(appeals, csv.DictReader(file))
    print("Класс                 Вручную  Присвоено  Верно")
    for kind in ("done", "unfulfilled", "refused", "unknown"):
        expected = sum(n for (g, _), n in matrix.items() if g == kind)
        predicted = sum(n for (_, p), n in matrix.items() if p == kind)
        print(f"{kind:20}{expected:8}{predicted:11}{matrix[kind, kind]:7}")
    correct = sum(n for (g,p),n in matrix.items() if g==p!="unknown")
    known = sum(n for (g,_),n in matrix.items() if g!="unknown")
    called = sum(n for (_,p),n in matrix.items() if p!="unknown")
    print(f"Обнаружено верных исходов: {correct}/{known}. Верных среди назначенных: {correct}/{called}.")
