"""Lyrics: a self-critique rubric (spec 4.5 step 3), the lyric-match score used to check a take against the words (step 5) and a synced .lrc writer (step 7).

The rubric is deliberately transparent heuristics (rhyme tails, repetition, syllable counts, a cliché list, script check). It ranks and flags; it does not claim to judge art.
User lyrics are accepted as written: they are scored and reported, never rewritten.
"""
from __future__ import annotations

import re
import unicodedata
from collections import Counter

CLICHES = ["broken heart", "fire in my soul", "dance all night", "set me free", "burning desire", "heart on fire", "tears like rain", "forever and ever", "love is a battlefield",
           "take my hand", "lost without you", "you complete me", "never let you go", "shining star", "touch the sky", "break the chains", "wings to fly", "end of time", "rise from the ashes", "tonight is the night"]
IMAGERY = set("""red blue green gold silver black white grey gray crimson amber rust ivory sky sun moon star stars rain storm snow wind river sea ocean wave waves shore sand stone mountain valley forest tree leaf
leaves rose flower field dust smoke ash fire flame ember light shadow glass mirror window door street road rail train bridge city lamp neon cigarette coffee kitchen bed bone skin hand hands eyes lips breath
pulse heart ribs spine fingers hair salt honey iron steel wire engine radio piano guitar drum drums bell bells autumn winter summer spring morning midnight dawn dusk""".split())
SCRIPTS = {"ja": ("HIRAGANA", "KATAKANA", "CJK"), "zh": ("CJK",), "ko": ("HANGUL",), "ar": ("ARABIC",), "ru": ("CYRILLIC",), "uk": ("CYRILLIC",), "hi": ("DEVANAGARI",), "he": ("HEBREW",), "th": ("THAI",), "el": ("GREEK",)}


def normalize_words(text: str) -> list[str]:
    t = unicodedata.normalize("NFKC", text.lower())
    t = re.sub(r"\[[^\]]*\]|\([^)]*\)", " ", t)              # [Chorus], (ad-libs)
    return re.findall(r"[\w']+", t, flags=re.UNICODE)


def _edit_distance(a: list[str], b: list[str]) -> int:
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return prev[-1]


def lyric_match(reference: str, transcript: str) -> dict:
    """1 minus the word error rate between the lyrics and what ASR heard, clipped to [0, 1]. The target for a delivered take is 0.90 or more."""
    ref, hyp = normalize_words(reference), normalize_words(transcript)
    if not ref:
        return {"match": 1.0 if not hyp else 0.0, "wer": 0.0, "ref_words": 0}
    wer = _edit_distance(ref, hyp) / len(ref)
    return {"match": round(max(0.0, 1.0 - wer), 4), "wer": round(wer, 4), "ref_words": len(ref)}


def syllables(word: str) -> int:
    w = re.sub(r"[^a-zA-Z]", "", word.lower())
    if not w:
        return 1 if re.search(r"[\u3040-\u30ff\u4e00-\u9fff\uac00-\ud7af]", word) else 0
    groups = re.findall(r"[aeiouy]+", w)
    n = len(groups)
    if w.endswith("e") and not w.endswith(("le", "ee")) and n > 1:
        n -= 1
    return max(1, n)


def line_syllables(line: str) -> int:
    cjk = re.findall(r"[\u3040-\u30ff\u4e00-\u9fff\uac00-\ud7af]", line)
    if cjk:
        return len(cjk)
    return sum(syllables(w) for w in re.findall(r"[^\W\d_]+", line, flags=re.UNICODE))


def _rhyme_key(line: str) -> str:
    words = normalize_words(line)
    if not words:
        return ""
    w = re.sub(r"[^a-z]", "", words[-1])
    m = re.search(r"[aeiouy]+[^aeiouy]*$", w)
    return (m.group(0) if m else w[-3:])[-3:]


def parse_sections(lyrics: str) -> list[tuple[str, list[str]]]:
    """Splits lyrics at [Verse]/[Chorus] style tags or blank lines into (name, lines)."""
    sections, name, cur = [], "verse", []
    for raw in lyrics.splitlines():
        line = raw.strip()
        tag = re.fullmatch(r"\[([^\]]+)\]", line)
        if tag:
            if cur:
                sections.append((name, cur))
            name, cur = tag.group(1).strip().lower(), []
        elif not line:
            if cur:
                sections.append((name, cur))
                name, cur = "verse", []
        else:
            cur.append(line)
    if cur:
        sections.append((name, cur))
    return sections


def rubric(lyrics: str, language: str = "en") -> dict:
    secs = parse_sections(lyrics)
    lines = [l for _, ls in secs for l in ls]
    if not lines:
        return {"score": 0.0, "scores": {}, "issues": ["there are no lyrics"], "fixes": ["write or supply lyrics, or ask for an instrumental"], "passes": False}
    scores: dict[str, float] = {}
    issues: list[str] = []
    fixes: list[str] = []
    norm = Counter(" ".join(normalize_words(l)) for l in lines if len(normalize_words(l)) >= 2)
    top, reps = (norm.most_common(1)[0] if norm else ("", 0))
    chorus_tags = sum(1 for n, _ in secs if "chorus" in n or "hook" in n)
    scores["hook"] = min(1.0, (reps - 1) / 2.0 + (0.25 if chorus_tags >= 2 else 0.0)) if reps >= 2 else (0.3 if chorus_tags else 0.0)
    if scores["hook"] < 0.5:
        issues.append("no line comes back often enough to work as a hook")
        fixes.append("repeat one short line (2 to 7 words) at least three times, ideally as the chorus opener")
    pairs = hits = 0
    for _, ls in secs:
        keys = [_rhyme_key(l) for l in ls]
        for i in range(len(keys)):
            for j in (i + 1, i + 2):
                if j < len(keys) and keys[i] and keys[j]:
                    pairs += 1
                    hits += keys[i] == keys[j] or (len(keys[i]) >= 2 and keys[i][-2:] == keys[j][-2:])
    scores["rhyme"] = (hits / pairs) if pairs else 0.5
    if language == "en" and scores["rhyme"] < 0.25:
        issues.append("very few lines rhyme")
        fixes.append("rhyme the line endings in pairs (AABB) or alternate lines (ABAB)")
    syl = [line_syllables(l) for l in lines]
    avg = sum(syl) / len(syl)
    spread = (sum((s - avg) ** 2 for s in syl) / len(syl)) ** 0.5
    scores["meter"] = max(0.0, 1.0 - spread / 5.0)
    scores["singability"] = max(0.0, 1.0 - (abs(avg - 8.5) - 3.5) / 6.0) if abs(avg - 8.5) > 3.5 else 1.0
    if scores["meter"] < 0.5:
        issues.append(f"line lengths vary a lot ({min(syl)} to {max(syl)} syllables), which makes the melody hard to fit")
        fixes.append("keep lines within two or three syllables of each other inside a section")
    if scores["singability"] < 0.6:
        issues.append(f"lines average {avg:.1f} syllables, outside a comfortable 5 to 12")
        fixes.append("shorten the longest lines or split them")
    words = [w for l in lines for w in normalize_words(l)]
    scores["imagery"] = min(1.0, sum(1 for w in words if w in IMAGERY) / max(1, len(words)) * 8) if language == "en" else 0.6
    if language == "en" and scores["imagery"] < 0.3:
        issues.append("little concrete imagery (things you can see, hear or touch)")
        fixes.append("swap abstract words for specific objects and places")
    low = " ".join(normalize_words(" ".join(lines)))
    found = [c for c in CLICHES if c in low]
    scores["originality"] = max(0.0, 1.0 - 0.34 * len(found))
    if found:
        issues.append("clichés: " + ", ".join(found))
        fixes.append("replace the clichés with an image only this song would have")
    want = SCRIPTS.get(language)
    letters = [ch for ch in " ".join(lines) if ch.isalpha()]
    if want and letters:
        ok = sum(1 for ch in letters if any(s in unicodedata.name(ch, "") for s in want))
        scores["language"] = ok / len(letters)
    elif letters:
        latin = sum(1 for ch in letters if "LATIN" in unicodedata.name(ch, ""))
        scores["language"] = latin / len(letters)
    else:
        scores["language"] = 0.0
    if scores["language"] < 0.8:
        issues.append(f"the text does not look like {language}")
        fixes.append(f"write the lyrics in {language}, or change the requested language")
    weights = {"hook": 2, "rhyme": 1, "meter": 1.5, "singability": 1, "imagery": 1, "originality": 1.5, "language": 2}
    score = sum(scores[k] * weights[k] for k in scores) / sum(weights[k] for k in scores)
    return {"score": round(score, 3), "scores": {k: round(v, 3) for k, v in scores.items()}, "issues": issues, "fixes": fixes, "passes": score >= 0.62 and scores["language"] >= 0.8 and scores["originality"] >= 0.5,
            "lines": len(lines), "avg_syllables": round(avg, 1), "hook_line": top if reps >= 2 else None}


def spread_lines(lines: list[str], windows: list[tuple[float, float]]) -> list[tuple[float, str]]:
    """Distribute lyric lines over vocal windows (start, end seconds) in proportion to their syllables: timestamps for the .lrc file."""
    if not lines or not windows:
        return []
    weights = [max(1, line_syllables(l)) for l in lines]
    total_t = sum(max(0.0, e - s) for s, e in windows)
    if total_t <= 0:
        return []
    out, wi, used = [], 0, 0.0
    budget = [max(0.0, e - s) for s, e in windows]
    total_w = sum(weights)
    for line, w in zip(lines, weights):
        pos = used / total_w * total_t
        acc = 0.0
        for k, b in enumerate(budget):
            if pos <= acc + b or k == len(budget) - 1:
                out.append((round(windows[k][0] + max(0.0, pos - acc), 2), line))
                break
            acc += b
        used += w
    return out


def to_lrc(timed: list[tuple[float, str]], title: str = "", artist: str = "") -> str:
    head = [f"[ti:{title}]"] if title else []
    head += [f"[ar:{artist}]"] if artist else []
    head.append("[by:Zeros]")
    body = []
    for t, text in timed:
        m, s = divmod(max(0.0, t), 60)
        body.append(f"[{int(m):02d}:{s:05.2f}]{text}")
    return "\n".join(head + body) + "\n"


def parse_lrc(text: str) -> list[tuple[float, str]]:
    out = []
    for line in text.splitlines():
        m = re.match(r"\[(\d+):(\d+(?:\.\d+)?)\](.*)", line)
        if m:
            out.append((int(m.group(1)) * 60 + float(m.group(2)), m.group(3)))
    return out
