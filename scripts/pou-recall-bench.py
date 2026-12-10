#!/usr/bin/env python3
"""D3 recall bench: deterministic 200-memory corpus, 50 queries.

Methods evaluated (no embeddings, no downloads, stdlib only):
  * ``episodic_substring`` -- the REAL production path today:
    ``agent.pou_episodic.episodic_recall`` (case-insensitive substring
    match over episode summaries, newest first).
  * ``keyword_token_overlap`` -- an in-script keyword baseline
    (token-set overlap, ties broken by ascending corpus id). This is
    a lab baseline, NOT a production path.

Metric definitions (single relevant doc per query, stated honestly):
  * ``precision_at_k`` = (# relevant in top-k) / k, averaged.
  * ``hit_at_k``       = 1 if the relevant doc is in top-k else 0,
    averaged (success@k). With one relevant doc, precision_at_3
    maxes at 1/3 -- hit_at_3 is the friendlier number, so both print.

Queries:
  * 35 lexical queries (exact adj+animal phrase from the target doc).
  * 15 zero-overlap paraphrases: every query token is a synonym that
    does NOT occur in the target doc (programmatically asserted with
    the same \w+ tokenizer). Keyword/substring methods are expected
    to score ~0 on this subset -- that is the honest baseline D3
    exists to measure, not a bench bug.

Exit code: 0 always (bench, not a gate), UNLESS ``--fail-under X``
is given, in which case exit 1 when ``hit_at_3`` of the primary
method (``episodic_substring``) is below X.

Usage:
    python3 scripts/pou-recall-bench.py [--json] [--fail-under 0.8]
"""

from __future__ import annotations

import argparse
import json
import pathlib
import re
import shutil
import statistics
import sys
import tempfile
import time

PROJECT_ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

_TOKEN_RE = re.compile(r"\w+")
_LEDGER_ID_RE = re.compile(r"\[turn #(\d+)\]")

# 20 adjectives x 10 animals = 200 unique (adj, animal) memories.
ADJECTIVES = [
    "crimson", "azure", "golden", "emerald", "ivory",
    "violet", "amber", "silver", "coral", "cobalt",
    "jade", "ruby", "pearl", "onyx", "topaz",
    "garnet", "indigo", "saffron", "turquoise", "magenta",
]
ANIMALS = [
    "fox", "wolf", "bear", "lynx", "otter",
    "badger", "falcon", "heron", "viper", "beetle",
]
PLACES = [
    "stone bridge", "pine forest", "quiet river", "old mill",
    "garden wall", "harbor pier", "desert dune", "snowy ridge",
    "marsh reeds", "cliff ledge",
]
OBJECTS = [
    "brass lantern", "wooden crate", "painted sign", "iron kettle",
    "cloth bundle", "glass bottle", "leather satchel", "copper bell",
    "paper map", "clay pot",
]
# Synonyms whose tokens must NOT appear in any corpus vocabulary.
# Verified by construction check in build_corpus() at runtime.
SYN_ADJ = {
    "crimson": "scarlet", "azure": "cerulean", "golden": "gilded",
    "emerald": "verdant", "ivory": "alabaster", "violet": "lavender",
    "amber": "honeyed", "silver": "argent", "coral": "peachy",
    "cobalt": "sapphire", "jade": "jadeite", "ruby": "red",
    "pearl": "motherofpearl", "onyx": "jetblack", "topaz": "citrine",
    "garnet": "almandine", "indigo": "deepblue", "saffron": "goldenrod",
    "turquoise": "aquamarine", "magenta": "fuchsia",
}
SYN_ANIMAL = {
    "fox": "vixen", "wolf": "timberwolf", "bear": "bruin",
    "lynx": "bobcat", "otter": "riverotter", "badger": "honeybadger",
    "falcon": "kestrel", "heron": "crane", "viper": "adder",
    "beetle": "scarab",
}

# 15 docs covering adjectives 0..14 (spread animals too): doc index
# = animal_group * 20 + adjective_index, animal_group = k % 10.
ZERO_OVERLAP_DOCS = [(k % 10) * 20 + k for k in range(15)]


def tokenize(text: str) -> set:
    return set(_TOKEN_RE.findall(text.lower()))


def build_corpus() -> list:
    """200 memory texts; doc index i has ledger_id i+1 once inserted."""
    docs = []
    for i in range(200):
        adj = ADJECTIVES[i % 20]
        animal = ANIMALS[(i // 20) % 10]
        place = PLACES[i % 10]
        obj = OBJECTS[(i // 10) % 10]
        docs.append("the %s %s rests near the %s beside the %s"
                    % (adj, animal, place, obj))
    assert len({(d.split()[1], d.split()[2]) for d in docs}) == 200
    return docs


def build_queries(docs: list) -> list:
    """50 queries: 35 lexical + 15 zero-overlap paraphrases."""
    queries = []
    zero_set = set(ZERO_OVERLAP_DOCS)
    lexical_docs = [i for i in range(200) if i not in zero_set][:35]
    for i in lexical_docs:
        words = docs[i].split()
        adj, animal = words[1], words[2]
        queries.append({
            "kind": "lexical",
            "text": "%s %s" % (adj, animal),
            "target_doc": i,
            "target_ledger_id": i + 1,
        })
    for i in ZERO_OVERLAP_DOCS:
        words = docs[i].split()
        adj, animal = words[1], words[2]
        text = "%s %s whereabouts" % (SYN_ADJ[adj], SYN_ANIMAL[animal])
        overlap = tokenize(text) & tokenize(docs[i])
        assert not overlap, "zero-overlap violated for doc %d: %s" % (i, overlap)
        queries.append({
            "kind": "zero_overlap",
            "text": text,
            "target_doc": i,
            "target_ledger_id": i + 1,
        })
    assert len(queries) == 50
    assert sum(1 for q in queries if q["kind"] == "zero_overlap") >= 15
    return queries


def seed_episode_db(docs: list) -> pathlib.Path:
    """Temp DB with 200 turn_episodes rows via the public episodic API."""
    from agent.pou_episodic import record_episode

    work = pathlib.Path(tempfile.mkdtemp(prefix="pou-recall-bench-"))
    db_path = work / "episodes.db"
    for i, doc in enumerate(docs):
        lid = record_episode(
            db_path, i + 1, "bench",
            [{"role": "user", "content": doc}], "", 0, 0, True,
        )
        assert lid == i + 1, (lid, i)
    return db_path


def rank_episodic(db_path: pathlib.Path, query: str, limit: int = 3) -> list:
    from agent.pou_episodic import episodic_recall

    ids = []
    for line in episodic_recall(db_path, query, limit=limit):
        m = _LEDGER_ID_RE.search(line)
        if m:
            ids.append(int(m.group(1)))
    return ids


def rank_keyword(docs: list, query: str, limit: int = 3) -> list:
    qtokens = tokenize(query)
    scored = []
    for i, doc in enumerate(docs):
        overlap = len(qtokens & tokenize(doc))
        scored.append((-overlap, i + 1))
    scored.sort()
    return [lid for _neg, lid in scored[:limit]]


def _scores(rankings: list) -> dict:
    """rankings: list of (target_ledger_id, [ranked ledger ids])."""
    p1 = p3 = h1 = h3 = 0.0
    n = len(rankings)
    for target, ranked in rankings:
        hits1 = 1 if ranked[:1] == [target] else 0
        hits3 = sum(1 for r in ranked[:3] if r == target)
        p1 += hits1 / 1
        p3 += hits3 / 3
        h1 += 1.0 if hits1 else 0.0
        h3 += 1.0 if hits3 else 0.0
    if n == 0:
        return {"precision_at_1": 0.0, "precision_at_3": 0.0,
                "hit_at_1": 0.0, "hit_at_3": 0.0, "n": 0}
    return {
        "precision_at_1": p1 / n,
        "precision_at_3": p3 / n,
        "hit_at_1": h1 / n,
        "hit_at_3": h3 / n,
        "n": n,
    }


def run_bench() -> dict:
    docs = build_corpus()
    queries = build_queries(docs)
    db_path = seed_episode_db(docs)
    try:
        rankings = {"episodic_substring": [], "keyword_token_overlap": []}
        by_kind = {
            "episodic_substring": {"lexical": [], "zero_overlap": []},
            "keyword_token_overlap": {"lexical": [], "zero_overlap": []},
        }
        per_query = []
        lat_ms = []
        for idx, q in enumerate(queries):
            t0 = time.perf_counter()
            epi = rank_episodic(db_path, q["text"], limit=3)
            lat_ms.append((time.perf_counter() - t0) * 1000.0)
            kw = rank_keyword(docs, q["text"], limit=3)
            rankings["episodic_substring"].append((q["target_ledger_id"], epi))
            rankings["keyword_token_overlap"].append((q["target_ledger_id"], kw))
            by_kind["episodic_substring"][q["kind"]].append((q["target_ledger_id"], epi))
            by_kind["keyword_token_overlap"][q["kind"]].append((q["target_ledger_id"], kw))
            per_query.append({
                "index": idx,
                "kind": q["kind"],
                "query": q["text"],
                "target_ledger_id": q["target_ledger_id"],
                "episodic_substring_top3": epi,
                "keyword_token_overlap_top3": kw,
            })
    finally:
        shutil.rmtree(str(db_path.parent), ignore_errors=True)

    lat_sorted = sorted(lat_ms)
    p95 = lat_sorted[min(len(lat_sorted) - 1, int(0.95 * len(lat_sorted)))] if lat_sorted else 0.0
    return {
        "corpus_memories": len(docs),
        "queries": len(queries),
        "zero_overlap_queries": sum(1 for q in queries if q["kind"] == "zero_overlap"),
        "lexical_queries": sum(1 for q in queries if q["kind"] == "lexical"),
        "methods": {
            name: {
                "overall": _scores(rankings[name]),
                "lexical": _scores(by_kind[name]["lexical"]),
                "zero_overlap": _scores(by_kind[name]["zero_overlap"]),
            }
            for name in rankings
        },
        "episodic_substring_latency_ms": {
            "mean": round(statistics.fmean(lat_ms), 3) if lat_ms else 0.0,
            "p95": round(p95, 3),
        },
        "per_query": per_query,
        "note": (
            "keyword_token_overlap is an in-script lab baseline, not a "
            "production path. precision_at_3 maxes at 1/3 with one "
            "relevant doc per query; hit_at_3 is success@3."
        ),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="D3 deterministic recall bench (200 memories, 50 queries)")
    ap.add_argument("--json", action="store_true", help="Machine-readable output (default)")
    ap.add_argument("--fail-under", type=float, default=None, metavar="X",
                    help="Exit 1 if episodic_substring hit_at_3 < X (default: bench only, exit 0)")
    args = ap.parse_args()

    report = run_bench()
    print(json.dumps(report, indent=2))
    if args.fail_under is not None:
        hit3 = report["methods"]["episodic_substring"]["overall"]["hit_at_3"]
        if hit3 < args.fail_under:
            print("FAIL: episodic_substring hit_at_3=%.4f < --fail-under %.4f"
                  % (hit3, args.fail_under), file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
