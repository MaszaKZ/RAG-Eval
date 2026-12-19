"""The test on a filing the system was never adjusted on: both systems, from saved rows, no calls.

    python scripts/unseen_report.py

The filing is NVIDIA's 10-Q for the quarter ended April 28, 2024. Its questions were drawn, written and
checked as `located.unseen` describes. Answers were graded by a model, and again by reviewers who saw
neither the reference answers nor which system an answer came from."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from rag_eval import capability, located  # noqa: E402

DIR = ROOT / "data_other/10q_fy25q1"
SYSTEMS = {"baseline": "chunks_300_500.jsonl", "improved": "chunks_layout_ctx_300_500.jsonl"}


def lines(path):
    return [json.loads(line) for line in open(path, encoding="utf-8")]


def results():
    """{system: {question: {found, right, accepted, contradicted}}} and the questions."""
    items = {i["id"]: i for i in lines(DIR / "located/items.jsonl") if i["verified"]}
    reviewed = json.loads((DIR / "located/review/grades.json").read_text(encoding="utf-8"))
    out = {}
    for name, chunks in SYSTEMS.items():
        text = {c["id"]: located._body(c["text"]) for c in lines(DIR / chunks)}
        out[name] = {r["id"]: {
            "found": located.anchors_found(items[r["id"]], "\n".join(text[c] for c in r["retrieved"])),
            "right": bool(capability.strict_full(r, items[r["id"]])),
            "accepted": reviewed[name][r["id"]]["grade"] == "correct",
            "contradicted": bool(r["contradicted"])}
            for r in lines(DIR / f"located/results/capability_rows_unseen_{name}.jsonl")}
    return out, items


def main():
    out, items = results()
    like = set(json.loads((DIR / "located/like_earlier.json").read_text(encoding="utf-8"))["questions"])
    one = [i for i in items if not items[i]["wide"]]
    groups = {"One place, all": one, "- the filing's body": [i for i in one if items[i]["stratum"] == "body"],
              "- its exhibits": [i for i in one if items[i]["stratum"] == "exhibits"],
              "- unlike any earlier question": [i for i in one if i not in like],
              "Several places": [i for i in items if items[i]["wide"]]}
    print("| Questions | n | Retrieved: baseline | improved | Right, model's grade: baseline | improved | "
          "Right, blind reviewers: baseline | improved |\n|---|---|---|---|---|---|---|---|")
    for name, ids in groups.items():
        print(f"| {name} | {len(ids)} | " + " | ".join(
            str(sum(out[s][i][k] for i in ids)) for k in ("found", "right", "accepted") for s in SYSTEMS) + " |")
    print("\nAnswers that contradict the document, one place: " +
          ", ".join(f"{s} {sum(out[s][i]['contradicted'] for i in one)}" for s in SYSTEMS))


if __name__ == "__main__":
    main()
