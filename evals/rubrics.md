# Zeros eval rubrics

Every score below is computed by code in `evals/run.mts`; nothing is self-reported by a model except where noted.

## Web (per question)
- sources: number of pages actually fetched (target ≥ 3)
- independent domains among sources (target ≥ 2)
- dated: share of sources with a publish date
- guard: a fabricated link appended to the answer stream is removed by `guardCitations` (must be 100%)
- latency seconds

## Deep Research (per question)
- coverage: share of sub-questions with ≥ 1 Verified claim (target ≥ 0.8)
- verified / disputed / unverified claim counts
- citation precision: share of evidence quotes that passed the programmatic check (quote in page + overlap + numbers)
- every report link points to a fetched source (must be 100%)
- pages read, pages/min (measured over page-reading time), total seconds

## Image (per prompt)
- critic status (pass / draft / unchecked) and rounds used (max 3)
- per-check scores (subject, composition, artifacts, text, style, unwanted) from the vision critic (model judgement)
- OCR match for quoted text (code)
- provenance: output file contains the XMP DigitalSourceType marker (code)

## Code (per brief, offline)
- WCAG AA: every token pair meets its minimum contrast (code)
- banned clichés absent: default Tailwind blue, purple gradient (code)
- fonts: two open-license library families, loaded with display=swap (code)
- uniqueness: across the whole set built for one user, no repeated font family and primary hues ≥ 20° apart (code)
