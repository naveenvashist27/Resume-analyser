"""Input validation and text normalisation.

validate_inputs() collects *all* problems (not just the first) and raises
InputValidationError with a list of {field, code, message} dicts.
"""
from __future__ import annotations

import json
import re
import unicodedata
from typing import Any

MAX_TEXT_CHARS = 100_000
MAX_SKILLS = 100
MAX_SKILL_CHARS = 60

_ZERO_WIDTH = dict.fromkeys(map(ord, "​‌‍⁠﻿­"), None)
_BULLETS = re.compile(r"^[ \t]*[•●▪◦‣▫■□➢➤►*]+[ \t]*", re.MULTILINE)
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_HAS_LETTER = re.compile(r"[^\W\d_]", re.UNICODE)


class InputValidationError(ValueError):
    def __init__(self, errors: list[dict]):
        self.errors = errors
        super().__init__("; ".join(f"{e['field']}: {e['message']}" for e in errors))


def _err(field: str, code: str, message: str) -> dict:
    return {"field": field, "code": code, "message": message}


def clean_text(text: str) -> str:
    """Unicode-normalise, drop invisible/control chars, unify bullets, collapse whitespace.
    Newlines are kept (the matcher uses them to tell sentences from keyword lists)."""
    text = unicodedata.normalize("NFKC", text).translate(_ZERO_WIDTH)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _CONTROL.sub(" ", text)
    text = _BULLETS.sub("- ", text)
    text = "\n".join(re.sub(r"[ \t ]+", " ", ln).strip() for ln in text.split("\n"))
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _check_text(value: Any, field: str, label: str) -> tuple[str | None, dict | None]:
    if not isinstance(value, str):
        return None, _err(field, "invalid_type", f"{label} must be a string, got {type(value).__name__}.")
    if not value.strip():
        kind = "empty" if value == "" else "only whitespace"
        return None, _err(field, "empty", f"{label} is {kind}. Provide the {label.lower()} as text.")
    cleaned = clean_text(value)
    if not _HAS_LETTER.search(cleaned):
        return None, _err(field, "no_readable_text",
                          f"{label} has no readable words (only digits, symbols or invisible characters). "
                          "If it came from a scanned PDF/image, run OCR first.")
    if len(cleaned) > MAX_TEXT_CHARS:
        return None, _err(field, "too_long", f"{label} exceeds {MAX_TEXT_CHARS:,} characters.")
    return cleaned, None


def _check_skills(value: Any) -> tuple[list[str] | None, list[dict]]:
    f = "required_skills"
    if not isinstance(value, (list, tuple)):
        return None, [_err(f, "invalid_type", "required_skills must be a list of strings.")]
    errors, out, seen = [], [], set()
    for i, s in enumerate(value):
        if not isinstance(s, str):
            errors.append(_err(f"{f}[{i}]", "invalid_type", f"Skill at position {i} must be a string."))
            continue
        s = re.sub(r"\s+", " ", unicodedata.normalize("NFKC", s)).strip()
        if not s:
            continue  # blank entries are ignored; an all-blank list is reported below
        if len(s) > MAX_SKILL_CHARS:
            errors.append(_err(f"{f}[{i}]", "too_long", f"Skill at position {i} exceeds {MAX_SKILL_CHARS} characters."))
        elif not _HAS_LETTER.search(s) and not re.search(r"[#+]", s):
            errors.append(_err(f"{f}[{i}]", "invalid_skill", f"Skill {s!r} contains no letters."))
        elif s.lower() not in seen:
            seen.add(s.lower())
            out.append(s)
    if not errors and not out:
        errors.append(_err(f, "empty", "required_skills is empty or contains only blank entries."))
    if len(out) > MAX_SKILLS:
        errors.append(_err(f, "too_many", f"At most {MAX_SKILLS} skills are allowed."))
    return out, errors


def validate_inputs(job_description: Any, resume_text: Any, required_skills: Any) -> tuple[str, str, list[str]]:
    errors: list[dict] = []
    jd, e1 = _check_text(job_description, "job_description", "Job description")
    cv, e2 = _check_text(resume_text, "resume_text", "Resume text")
    skills, e3 = _check_skills(required_skills)
    errors += [e for e in (e1, e2) if e] + e3
    if errors:
        raise InputValidationError(errors)
    return jd, cv, skills


def validate_job(job_description: Any, required_skills: Any) -> tuple[str, list[str]]:
    """Validate only the JD and skills (used when ranking many resumes against one job)."""
    jd, e1 = _check_text(job_description, "job_description", "Job description")
    skills, e2 = _check_skills(required_skills)
    errors = ([e1] if e1 else []) + e2
    if errors:
        raise InputValidationError(errors)
    return jd, skills


def parse_skill_list(raw: str) -> list:
    """Parse skills typed into a form: a JSON array ('["Python", "SQL"]') or a comma/newline list."""
    raw = raw.strip()
    if raw.startswith("["):
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            raise InputValidationError([_err("required_skills", "invalid_json",
                                             "required_skills looks like JSON but could not be parsed.")]) from None
    return [s for s in re.split(r"[,\n]", raw) if s.strip()]
