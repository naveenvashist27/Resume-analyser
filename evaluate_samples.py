"""Run all five sample cases and compare expected vs actual ranking.

Expected ranks were fixed by hand BEFORE looking at scores:
strong (1) > partial (2) > keyword-heavy/no experience (3) > unrelated (4); empty must be rejected.
This is a 4-case smoke test, not an accuracy measurement.
"""
import json
from pathlib import Path

from resume_matcher import analyze
from resume_matcher.matcher import STUFFING_CAP
from resume_matcher.normalize import InputValidationError

D = Path(__file__).parent / "sample_data"
JD = (D / "job_description.txt").read_text(encoding="utf-8")
SK = json.loads((D / "required_skills.json").read_text(encoding="utf-8"))
EXPECTED = {"1_strong_match": 1, "2_partial_match": 2, "4_keyword_heavy_weak": 3, "3_unrelated_profile": 4}

rows = {}
for f in sorted((D / "resumes").glob("*.txt")):
    try:
        r = analyze(JD, f.read_text(encoding="utf-8"), SK)
        rows[f.stem] = r
    except InputValidationError as e:
        print(f"{f.stem:<22} REJECTED -> {e.errors[0]['code']}: {e.errors[0]['message']}")

order = sorted(rows, key=lambda k: -rows[k]["similarity_score"])
print(f"\n{'case':<22}{'score':>6}{'exp.rank':>9}{'act.rank':>9}  matched  tfidf  coverage")
for k in order:
    r = rows[k]
    print(f"{k:<22}{r['similarity_score']:>6}{EXPECTED[k]:>9}{order.index(k) + 1:>9}  "
          f"{len(r['matched_skills'])}/{len(SK)}     {r['components']['tfidf_similarity_score']:>3}    "
          f"{r['components']['skill_coverage_score']:>3}")
print("\nRanking matches expectation:", [k for k in order] == sorted(EXPECTED, key=EXPECTED.get))

kh = rows["4_keyword_heavy_weak"]
c = kh["components"]
uncapped = round(100 * 0.7 * c["skill_coverage_score"] / 100 + 0.3 * c["tfidf_similarity_score"])
print(f"\nKeyword-heavy case: uncapped score would be {uncapped}, capped to {STUFFING_CAP}; "
      f"partial-match case scores {rows['2_partial_match']['similarity_score']}.")
