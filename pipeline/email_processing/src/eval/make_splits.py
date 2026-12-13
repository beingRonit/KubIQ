"""Deterministic sender-family grouped E1-v2 split creation.

The original E1 split and model are historical artifacts. This module creates
new split files and refuses to overwrite existing outputs.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import random
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

SPLIT_RATIOS = {"train": 0.70, "validation": 0.15, "test": 0.15}
SPLIT_COUNTS_40 = {"train": 28, "validation": 6, "test": 6}


def _target_group_counts(n_groups: int) -> dict[str, int]:
    raw = {name: n_groups * ratio for name, ratio in SPLIT_RATIOS.items()}
    counts = {name: math.floor(value) for name, value in raw.items()}
    for name in sorted(raw, key=lambda x: (-(raw[x] - counts[x]), list(SPLIT_RATIOS).index(x)))[: n_groups - sum(counts.values())]:
        counts[name] += 1
    return counts


def _objective(counts: dict[str, Counter], totals: Counter) -> float:
    # Equalize each class's share of rows to the requested split ratios.
    score = 0.0
    for split, ratio in SPLIT_RATIOS.items():
        for label in ("0", "1"):
            share = counts[split][label] / totals[label]
            score += (share - ratio) ** 2 / ratio
    return score


def build_family_assignment(email_rows, seed: int = 42):
    """Return deterministic family assignments and support summary.

    Families are indivisible. A seeded multi-start swap search minimizes class
    row-share deviation while enforcing both labels in every partition.
    """
    grouped: dict[str, Counter] = defaultdict(Counter)
    for row in email_rows:
        family = str(row["sender_family_id"])
        label = str(row["is_transaction"])
        if label not in ("0", "1"):
            raise ValueError(f"invalid binary label for family {family}")
        grouped[family][label] += 1
    if len(grouped) < 3:
        raise ValueError("at least three sender families are required")
    totals = Counter()
    for counts in grouped.values():
        totals.update(counts)
    mixed = sorted(f for f, c in grouped.items() if c["0"] and c["1"])
    if len(mixed) < 3:
        raise ValueError("two-class grouped split is infeasible: fewer than three mixed-class families")
    targets = _target_group_counts(len(grouped))
    if any(targets[s] < 1 for s in SPLIT_RATIOS):
        raise ValueError("not enough families for three non-empty partitions")

    rng = random.Random(seed)
    best_assignment = None
    best_score = float("inf")
    starts = 64
    steps_per_start = 12000
    names = tuple(SPLIT_RATIOS)

    for _ in range(starts):
        mixed_order = mixed[:]
        rng.shuffle(mixed_order)
        assignment = {f: "train" for f in mixed_order[:len(mixed_order) - 2]}
        assignment[mixed_order[-2]] = "validation"
        assignment[mixed_order[-1]] = "test"

        positive_only = [f for f, c in grouped.items() if c["0"] == 0]
        rng.shuffle(positive_only)
        for split in names:
            needed = targets[split] - sum(v == split for v in assignment.values())
            if needed < 0:
                raise ValueError("mixed-class families exceed a partition's family capacity")
            for family in positive_only[:needed]:
                assignment[family] = split
            del positive_only[:needed]
        if positive_only:
            raise ValueError("family assignment did not fill all partition capacities")

        part_counts = {s: Counter() for s in names}
        members = {s: [f for f, assigned in assignment.items() if assigned == s] for s in names}
        for s in names:
            for f in members[s]:
                part_counts[s].update(grouped[f])
        score = _objective(part_counts, totals)

        for step in range(steps_per_start):
            a, b = rng.sample(names, 2)
            fa, fb = rng.choice(members[a]), rng.choice(members[b])
            ca, cb = grouped[fa], grouped[fb]
            # Do not leave any partition without either class.
            if any(part_counts[a][label] - ca[label] + cb[label] == 0 for label in ("0", "1")):
                continue
            if any(part_counts[b][label] - cb[label] + ca[label] == 0 for label in ("0", "1")):
                continue
            part_counts[a].subtract(ca)
            part_counts[a].update(cb)
            part_counts[b].subtract(cb)
            part_counts[b].update(ca)
            candidate = _objective(part_counts, totals)
            progress = step / max(1, steps_per_start - 1)
            temperature = 0.003 * (1.0 - progress) + 0.00001
            accept = candidate <= score or rng.random() < math.exp((score - candidate) / temperature)
            if accept:
                members[a].remove(fa)
                members[a].append(fb)
                members[b].remove(fb)
                members[b].append(fa)
                assignment[fa], assignment[fb] = b, a
                score = candidate
            else:
                part_counts[a].subtract(cb)
                part_counts[a].update(ca)
                part_counts[b].subtract(ca)
                part_counts[b].update(cb)

        if score < best_score:
            best_score = score
            best_assignment = dict(assignment)

    assert best_assignment is not None
    summary = {
        "family_counts": {s: sum(v == s for v in best_assignment.values()) for s in names},
        "class_support": {
            s: {"negative": sum(grouped[f]["0"] for f, v in best_assignment.items() if v == s),
                "positive": sum(grouped[f]["1"] for f, v in best_assignment.items() if v == s)}
            for s in names
        },
        "mixed_class_families": len(mixed),
        "objective": best_score,
        "method": "seeded 64-start family-level simulated annealing; fixed 70/15/15 group counts; preserve both labels in every partition",
    }
    return best_assignment, summary


def validate_family_assignment(email_rows, assignment):
    errors = []
    known = {str(r["sender_family_id"]) for r in email_rows}
    if set(assignment) != known:
        errors.append(f"family coverage mismatch: missing={len(known-set(assignment))}, unknown={len(set(assignment)-known)}")
    counts = {s: Counter() for s in SPLIT_RATIOS}
    seen_ids = set()
    for row in email_rows:
        eid = str(row["email_id"])
        if eid in seen_ids:
            errors.append("duplicate email_id in source labels")
            break
        seen_ids.add(eid)
        split = assignment.get(str(row["sender_family_id"]))
        if split not in counts:
            errors.append(f"missing or invalid split for family {row['sender_family_id']}")
            continue
        counts[split][str(row["is_transaction"])] += 1
    if any(not counts[s]["0"] or not counts[s]["1"] for s in counts):
        errors.append("every split must contain both transaction classes")
    if any(sum(assignment.get(f) == s for f in known) != target for s, target in _target_group_counts(len(known)).items()):
        errors.append("group counts do not match requested ratios")
    return errors


def write_split(dataset: str, out_csv: str, out_json: str, seed: int = 42):
    csv_path, json_path = Path(out_csv), Path(out_json)
    if csv_path.exists() or json_path.exists():
        raise FileExistsError("refusing to overwrite an existing split or metadata file")
    labels_path = Path(dataset) / "gt_emails.csv"
    with labels_path.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assignment, summary = build_family_assignment(rows, seed)
    errors = validate_family_assignment(rows, assignment)
    if errors:
        raise ValueError("invalid family split: " + "; ".join(errors))
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.parent.mkdir(parents=True, exist_ok=True)
    out_rows = sorted((r["email_id"], r["sender_family_id"], assignment[r["sender_family_id"]]) for r in rows)
    csv_bytes = ("email_id,sender_family_id,split\n" + "".join(f"{e},{f},{s}\n" for e, f, s in out_rows)).encode("utf-8")
    meta = json.loads((Path(dataset) / "meta.json").read_text(encoding="utf-8"))
    metadata = {
        "frozen": True, "seed": seed, "dataset": str(Path(dataset).as_posix()),
        "generator_version": meta.get("generator_version"),
        "ratios_requested": SPLIT_RATIOS, "algorithm": summary["method"],
        "family_counts": summary["family_counts"], "class_support": summary["class_support"],
        "mixed_class_family_count": summary["mixed_class_families"],
        "objective": summary["objective"],
        "assignment_sha256": hashlib.sha256(csv_bytes).hexdigest(),
        "source_label_rows": len(rows),
        "limitations": ["Only five source families contain negative examples; each validation/test split can draw negative evidence from only one or a small number of independent families."],
    }
    json_bytes = (json.dumps(metadata, indent=2) + "\n").encode("utf-8")
    tmp_paths = []
    try:
        for path, content in ((csv_path, csv_bytes), (json_path, json_bytes)):
            fd, name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
            tmp_paths.append(Path(name))
            with os.fdopen(fd, "wb") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
        os.replace(tmp_paths[0], csv_path)
        tmp_paths.pop(0)
        os.replace(tmp_paths[0], json_path)
        tmp_paths.pop(0)
    except Exception:
        for path in tmp_paths:
            path.unlink(missing_ok=True)
        if csv_path.exists() and not json_path.exists():
            csv_path.unlink()
        raise
    return metadata


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", default="data/email_processing/synthetic/stage5_v010_50_final")
    parser.add_argument("--out", default="data/splits/e1_split_v2.csv")
    parser.add_argument("--metadata", default="data/splits/e1_split_v2.json")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args(argv)
    result = write_split(args.dataset, args.out, args.metadata, args.seed)
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
