# Approach and limitations

## What the score is
`similarity_score` (0-100) = 70% required-skill coverage + 30% TF-IDF cosine similarity between the
job description and the resume. It measures **text relevance**, not hiring probability or job
performance. A recruiter makes the decision.

## Why TF-IDF + cosine (instead of sentence embeddings)
| | TF-IDF + cosine (chosen) | Pretrained sentence embeddings |
|---|---|---|
| Setup | `scikit-learn` only, runs offline, instant | Model download (100s of MB), slower start |
| Explainable | Yes: score traces to shared terms | Opaque vectors |
| Deterministic | Yes | Yes, but model/version dependent |
| Semantics | None: "built web services" vs "developed APIs" share no terms | Captures paraphrase and synonyms |
| Bias risk | Low surface area | Inherits biases of the pretrained model, harder to audit |

Chosen for transparency and zero model dependencies, which suits a review-support tool.
Embeddings are the natural upgrade if paraphrase handling matters more than auditability.

## Skill matching
- Required skills are matched with word-boundary regexes, never plain substrings.
- Case-insensitive; separator variants are generated (`Node.js` = `nodejs` = `node js` = `node-js`;
  `Next.js` = `nextjs`) plus an alias table (`Postgres`, `k8s`, `csharp`, ...).
- Skills of 1-2 letters (`Go`, `R`, `C`) are matched case-sensitively.
- No look-alike matches: `Java` != `JavaScript`, `SQL` != `MySQL`/`NoSQL`, `Git` != `digital`,
  `node` != `Node.js`, `C` != `C++`, `.NET` != `internet`.
- A skill that appears only in a bare keyword list gets 40% credit instead of 100%.

## Known limitations (not exhaustive)
1. **Keyword stuffing is only partly detected.** Detection relies on lines that look like keyword
   lists. In the sample set the stuffed resume's uncapped score was 38 versus 37 for the genuine
   partial match, so the cap (30) is what keeps the ranking correct; without it they nearly tie.
   A resume that wraps each keyword in a short sentence ("Worked with Docker on projects.") is not
   flagged and gets full skill credit (see `test_known_limitation_sentence_style_stuffing_evades_detection`).
   Hidden white-on-white text is not detectable from plain text.
2. **No semantic understanding.** Paraphrases, related tools (e.g. Flask vs FastAPI) and
   transferable skills score zero unless listed as aliases.
3. **IDF is fitted on only two documents** (the JD and one resume), so term weighting is weak. A
   background corpus of real JDs/resumes would give better weights.
4. **Calibration is arbitrary.** `SIM_FULL_AT = 0.5`, the 70/30 weights, the 0.4 list-only credit and
   the cap of 30 are hand-picked, not learned from data. The score is a ranking aid, not a calibrated
   probability, and thresholds like "strong" (>=70) are conventions.
5. **Skill-negation and context are ignored**: "no experience with Docker" still matches Docker.
6. **Alias table is small** and English-only. Unknown skills match only on their own spelling and
   generated separator variants.
7. **Text-layer extraction only**: PDF (pypdf) and DOCX (python-docx, including tables) text is
   extracted, but there is no OCR, so scanned PDFs are rejected. Multi-column or heavily designed
   layouts may extract in a jumbled order, which can split keyword lists across lines.

## Evaluation status
Only 4 hand-written fictional resumes plus one empty input have been run (`evaluate_samples.py`). That
is a smoke test of ordering, not an accuracy measurement. No precision/recall or correlation with
recruiter judgement has been measured.
