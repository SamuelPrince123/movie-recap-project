from pathlib import Path

# ---- Part 1: script_generator.py ----
p = Path("backend/app/script_generator.py")
s = p.read_text(encoding="utf-8")

if "def validate_and_fix_script" in s:
    print("script_generator.py already has validate_and_fix_script — skipping")
else:
    addition = '''

# ============================================================
# Validation + auto-fix for clip_synced mode
# ============================================================

class SectionFix(BaseModel):
    order: int = Field(description="1-based order of the section being fixed")
    narration: str = Field(description="Rewritten narration hitting the target word count")


class SectionFixBatch(BaseModel):
    fixed_sections: list[SectionFix] = Field(description="All sections that were fixed")


FIX_PROMPT = """You are fixing narration sections whose length is wrong for their target duration.

You receive:
- A list of sections that are TOO SHORT or TOO LONG for their target duration.
- For each: target duration (seconds), target word count, current word count, current narration.

YOUR JOB:
- Rewrite ONLY the listed sections so each hits its target word count.
- Keep the SAME story content, characters, and events. Do NOT invent new material.
- Keep the SAME human-friendly style: short sentences, simple words, contractions.

WORD COUNT RULES (CRITICAL - Gemini is failing at this):
- Target word count is the PRIMARY constraint.
- Your new narration MUST be within +/-12% of target.
- If target is 32 words, write 28-36 words.
- Count carefully BEFORE finalizing.

For TOO SHORT sections:
- Expand with more description, more detail, more beats from the scene.
- Add character reactions, mood, atmosphere, lighting, sound.
- Break beats into more sentences.

For TOO LONG sections:
- Trim to essential beats only.
- Remove secondary details, redundant descriptions.

Return ONLY the fixed sections. Preserve the order field exactly."""


def _find_bad_sections(sections, wpm=3.2, low=0.85, high=1.15):
    """Return list of sections whose word count is out of tolerance."""
    bad = []
    for sec in sections:
        order = sec.get("order", 0)
        if order == 2:
            continue  # intentionally short scene 2 - skip
        target_dur = float(sec.get("target_duration_seconds", 0) or 0)
        if target_dur <= 0:
            continue
        target_words = int(target_dur * wpm)
        if target_words < 5:
            continue
        actual_words = len(sec.get("narration", "").split())
        ratio = actual_words / target_words if target_words > 0 else 1.0
        if ratio < low or ratio > high:
            bad.append({
                "order": order,
                "target_duration_seconds": target_dur,
                "target_words": target_words,
                "actual_words": actual_words,
                "ratio": round(ratio, 2),
                "current_narration": sec.get("narration", ""),
            })
    return bad


def _fix_sections_with_gemini(sections, bad_sections, movie_title):
    """Ask Gemini to fix just the bad sections. Returns dict order -> narration."""
    lines = [f"Movie: {movie_title}", f"\\n{len(bad_sections)} section(s) need fixing:\\n"]
    for bad in bad_sections:
        lines.append(f"--- SECTION {bad['order']} ---")
        lines.append(f"Target duration: {bad['target_duration_seconds']}s")
        lines.append(f"Target words: {bad['target_words']}")
        lines.append(f"Current words: {bad['actual_words']} (ratio: {bad['ratio']})")
        lines.append(f"Current narration: {bad['current_narration']}")
        lines.append("")

    context = "\\n".join(lines)
    response = generate_content(
        contents=[context + "\\n\\n" + FIX_PROMPT],
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=SectionFixBatch,
            temperature=0.4,
        ),
    )

    if not response.text:
        raise RuntimeError("Gemini returned empty fix response")

    batch = SectionFixBatch.model_validate_json(response.text)
    return {f.order: f.narration for f in batch.fixed_sections}


def validate_and_fix_script(script_data, max_retries=1):
    """Validate section word counts + auto-fix with Gemini if needed.

    Returns: (script_data, validation_info)
    """
    wpm = 3.2
    sections = script_data.get("sections") or []
    movie_title = script_data.get("movie_title", "")

    validation = {
        "wpm_used": wpm,
        "sections_checked": len(sections),
        "bad_initially": 0,
        "retries": 0,
        "fixed_count": 0,
        "bad_after": 0,
        "details": [],
    }

    bad = _find_bad_sections(sections, wpm=wpm)
    validation["bad_initially"] = len(bad)

    if not bad:
        print(f"[validate] all {len(sections)} sections in range - no fix needed", flush=True)
        return script_data, validation

    print(f"[validate] {len(bad)}/{len(sections)} sections out of range: "
          + ", ".join(f"#{b['order']}({b['ratio']:.2f})" for b in bad[:8]),
          flush=True)

    for attempt in range(max_retries):
        try:
            fixed = _fix_sections_with_gemini(sections, bad, movie_title)
        except Exception as e:
            print(f"[validate] fix call {attempt + 1} failed: {e}", flush=True)
            break

        for sec in sections:
            if sec["order"] in fixed:
                sec["narration"] = fixed[sec["order"]]

        # Rebuild full_script (sorted by order)
        script_data["full_script"] = " ".join(
            s.get("narration", "") for s in sorted(sections, key=lambda x: x.get("order", 0))
        )

        validation["retries"] += 1
        validation["fixed_count"] += len(fixed)

        bad = _find_bad_sections(sections, wpm=wpm)
        print(f"[validate] retry {attempt + 1}: fixed {len(fixed)} -> {len(bad)} still bad", flush=True)
        if not bad:
            break

    validation["bad_after"] = len(bad)
    validation["details"] = [
        {"order": b["order"], "ratio": b["ratio"],
         "actual_words": b["actual_words"], "target_words": b["target_words"]}
        for b in bad
    ]
    return script_data, validation
'''
    s = s.rstrip() + addition + "\n"
    p.write_text(s, encoding="utf-8")
    print("script_generator.py: validate_and_fix_script added")

# ---- Part 2: main.py ----
p2 = Path("backend/app/main.py")
s2 = p2.read_text(encoding="utf-8")

# 2a. Update import
old_imp = "from backend.app.script_generator import generate_script"
new_imp = "from backend.app.script_generator import generate_script, validate_and_fix_script"

if old_imp in s2 and "validate_and_fix_script" not in s2[:2000]:
    s2 = s2.replace(old_imp, new_imp, 1)
    print("main.py: import updated")
else:
    print("main.py: import already includes validate_and_fix_script")

# 2b. Insert validation call after generate_script, before job.status = "completed"
anchor = '''        raise HTTPException(500, f"Script failed: {msg}")

    job.status = "completed"'''

new_block = '''        raise HTTPException(500, f"Script failed: {msg}")

    # Validate section word counts + auto-fix with Gemini if needed (clip_synced only)
    if mode == "clip_synced" and isinstance(script, dict):
        try:
            script, validation = validate_and_fix_script(script, max_retries=1)
            script["validation"] = validation
            print(f"[script] validation: bad {validation['bad_initially']} -> "
                  f"bad_after {validation['bad_after']} after {validation['retries']} retry",
                  flush=True)
        except Exception as e:
            print(f"[script] validation error (non-fatal): {e}", flush=True)
            script["validation"] = {"error": str(e)}

    job.status = "completed"'''

if anchor not in s2:
    print("!! main.py: anchor for validation insertion not found")
    raise SystemExit(1)

s2 = s2.replace(anchor, new_block, 1)
print("main.py: validation inserted in script_project")

p2.write_text(s2, encoding="utf-8")

# ---- Syntax check both ----
import py_compile
try:
    py_compile.compile(str(p), doraise=True)
    print("script_generator.py syntax OK")
except Exception as e:
    print(f"!! script_generator.py SYNTAX ERROR: {e}")
    raise SystemExit(1)

try:
    py_compile.compile(str(p2), doraise=True)
    print("main.py syntax OK")
except Exception as e:
    print(f"!! main.py SYNTAX ERROR: {e}")
    raise SystemExit(1)

print("\\nSUCCESS: validate+fix pipeline added")
