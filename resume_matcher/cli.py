"""CLI.

  python -m resume_matcher.cli --samples
  python -m resume_matcher.cli --jd jd.txt --resume cv.txt --skills "Python,SQL,Docker"
  python -m resume_matcher.cli --jd jd.txt --resume cv.txt --skills skills.json
  python -m resume_matcher.cli --jd jd.docx --resume cv.pdf --skills "Python,SQL"
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .matcher import analyze
from .normalize import InputValidationError
from .parsing import FileParseError, extract_text

SAMPLE_DIR = Path(__file__).resolve().parent.parent / "sample_data"


def _read(path: str) -> str:
    """Plain text from a .txt, .pdf or .docx file ("" when no path is given)."""
    return extract_text(Path(path).name, Path(path).read_bytes()) if path else ""


def _skills(arg: str) -> list[str]:
    p = Path(arg) if arg else None
    if p and p.suffix == ".json" and p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return [s for s in arg.split(",")] if arg else []


def run_samples() -> None:
    jd = (SAMPLE_DIR / "job_description.txt").read_text(encoding="utf-8")
    skills = json.loads((SAMPLE_DIR / "required_skills.json").read_text(encoding="utf-8"))
    for f in sorted((SAMPLE_DIR / "resumes").glob("*.txt")):
        print(f.stem)
        try:
            r = analyze(jd, f.read_text(encoding="utf-8"), skills)
        except InputValidationError as e:
            for err in e.errors:
                print(f"  ERROR [{err['field']}] {err['message']}")
            continue
        print(f"  score={r['similarity_score']}  matched={len(r['matched_skills'])}/{len(skills)}  "
              f"missing={', '.join(r['missing_skills']) or '-'}")
        print(f"  {r['explanation']}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--samples", action="store_true", help="run all bundled sample resumes")
    ap.add_argument("--jd", default="")
    ap.add_argument("--resume", default="")
    ap.add_argument("--skills", default="", help="comma list or path to .json list")
    a = ap.parse_args()
    if a.samples:
        return run_samples()
    try:
        print(json.dumps(analyze(_read(a.jd), _read(a.resume), _skills(a.skills)), indent=2))
    except InputValidationError as e:
        print(json.dumps({"errors": e.errors}, indent=2))
        sys.exit(2)
    except FileParseError as e:
        print(json.dumps({"errors": [e.error]}, indent=2))
        sys.exit(2)


if __name__ == "__main__":
    main()
