"""Compare the tool's output with the planted errors, over several random datasets."""
from generate_data import generate
from reconcile import MATCHED, reconcile


def score(seed):
    books, gstr2b, truth = generate(seed)
    result = reconcile(books, gstr2b)
    by_book = {r["books_id"]: r["status"] for _, r in result.iterrows() if r["books_id"]}
    by_gst = {r["gstr2b_id"]: r["status"] for _, r in result.iterrows() if r["gstr2b_id"]}
    counts = {"errors": 0, "flagged": 0, "right_reason": 0, "clean": 0, "false_flags": 0}
    for _, t in truth.iterrows():
        got = by_book[t["books_id"]] if t["books_id"] else by_gst[t["gstr2b_id"]]
        if t["expected"] == MATCHED:
            counts["clean"] += 1
            counts["false_flags"] += got != MATCHED
        else:
            counts["errors"] += 1
            counts["flagged"] += got != MATCHED
            counts["right_reason"] += got == t["expected"]
    return counts


if __name__ == "__main__":
    runs = [score(seed) for seed in range(1, 21)]
    total = {k: sum(r[k] for r in runs) for k in runs[0]}
    print(f"Datasets tested:          {len(runs)}")
    print(f"Planted errors flagged:   {total['flagged']} / {total['errors']}")
    print(f"Flagged for right reason: {total['right_reason']} / {total['errors']}"
          f" ({total['right_reason'] / total['errors']:.1%})")
    print(f"False flags:              {total['false_flags']} / {total['clean']} clean invoices")
