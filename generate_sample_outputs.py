"""Writes sample_data/sample_request.json and sample_outputs/<case>.json for every sample resume."""
import json
from pathlib import Path

from resume_matcher import analyze
from resume_matcher.normalize import InputValidationError

root = Path(__file__).parent
D, OUT = root / "sample_data", root / "sample_outputs"
OUT.mkdir(exist_ok=True)
jd = (D / "job_description.txt").read_text(encoding="utf-8")
skills = json.loads((D / "required_skills.json").read_text(encoding="utf-8"))

req = {"job_description": jd, "resume_text": (D / "resumes/2_partial_match.txt").read_text(encoding="utf-8"),
       "required_skills": skills}
(D / "sample_request.json").write_text(json.dumps(req, indent=2), encoding="utf-8")

for f in sorted((D / "resumes").glob("*.txt")):
    try:
        out = analyze(jd, f.read_text(encoding="utf-8"), skills)
    except InputValidationError as e:
        out = {"errors": e.errors}          # same body the API returns with HTTP 422
    (OUT / f"{f.stem}.json").write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    print("wrote", f.stem)
