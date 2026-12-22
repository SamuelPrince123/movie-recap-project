from pathlib import Path

p = Path("backend/app/script_generator.py")
s = p.read_text(encoding="utf-8")

# ---- 1. Add a shared STYLE block ----
style_block = '''SCRIPT_PROMPT_FULL = """You are writing a YouTube movie-recap narration script.

YOU ARE TELLING A STORY TO A FRIEND — NOT READING A WIKI PAGE.

VOICE RULES (CRITICAL — follow every one):
- Write like a real YouTuber talking to their audience. Warm, casual, clear.
- SHORT SENTENCES. 8-14 words. Break long thoughts into 2-3 shorter ones.
- SIMPLE EVERYDAY WORDS. "scared" not "frightened", "big" not "enormous",
  "grabs" not "procures", "decides" not "endeavors", "runs" not "proceeds".
- USE CONTRACTIONS. "he's", "she'll", "doesn't", "it's", "won't".
- TALK DIRECTLY. "Here's what happens next…", "But then everything changes.",
  "So he does something you wouldn't expect."
- AVOID FORMAL OR ROBOTIC WORDS: never use "subsequently", "commenced",
  "endeavored", "proceeded to", "in the wake of", "utilizing", "ascertain".
- AVOID PASSIVE VOICE. Say "the gangster grabs him", not "he is grabbed by the gangster".
- VARY SENTENCE LENGTH. Short. Then medium. Then short again. Natural rhythm.
- NO STIFF TRANSITIONS. Skip "Furthermore", "Moreover", "In addition".
  Use "But", "So", "Then", "And then", "Now", "Here's the thing".
- NO ROBOTIC PERFECTION. Small imperfections make it sound human — but stay
  clean and professional. Not slang.

THE STORY MUST STILL BE ACCURATE. Simple language, correct facts.

You receive:
- A verified chronological storyline (acts, characters, climax, ending, themes, uncertainties).
- The movie title.

YOUR JOB:
- Tell the COMPLETE story from beginning to end, in the human voice above.
- Follow the storyline's chronological acts.
- Introduce each character briefly when they first appear.
- Target roughly 90 seconds of narration per act (about 220-260 words per act).
  Aim for 5-9 minutes total.
- DO NOT invent scenes, characters, or dialogue not supported by the storyline.
- DO NOT copy dialogue or another creator's recap. Write in your own words.
- DO NOT mention "the clip" or that this is a recap video in the narration itself.
- For uncertainties, use soft phrasing: "it seems like", "the movie hints that".
- Provide FULL SCRIPT as one continuous piece AND ordered sections.
- Duration: ~150 spoken words per minute. Round to nearest 5 seconds."""'''

old_prompt_start = 'SCRIPT_PROMPT_FULL = """You are writing a professional YouTube movie-recap narration script.'
old_prompt_end = '''- Provide the FULL SCRIPT as one continuous piece AND as ordered sections.
- Duration estimate: ~150 spoken words per minute. Round to nearest 5 seconds."""'''

idx1 = s.find(old_prompt_start)
idx2 = s.find(old_prompt_end)
if idx1 == -1 or idx2 == -1:
    print("!! full_movie prompt block not found")
    raise SystemExit(1)
s = s[:idx1] + style_block + s[idx2 + len(old_prompt_end):]
print("1/2 SCRIPT_PROMPT_FULL rewritten in human voice")

# ---- 2. Rewrite SCRIPT_PROMPT_CLIP_SYNCED — keep timing rules, add human voice ----
new_clip = '''SCRIPT_PROMPT_CLIP_SYNCED = """You are writing a YouTube movie-recap narration that is TIMED to match a specific movie clip.

YOU ARE TELLING A STORY TO A FRIEND — NOT READING A WIKI PAGE.

VOICE RULES (CRITICAL — follow every one):
- Write like a real YouTuber talking to their audience. Warm, casual, clear.
- SHORT SENTENCES. 8-14 words. Break long thoughts into 2-3 shorter ones.
- SIMPLE EVERYDAY WORDS. "scared" not "frightened", "big" not "enormous",
  "grabs" not "procures", "decides" not "endeavors", "runs" not "proceeds".
- USE CONTRACTIONS. "he's", "she'll", "doesn't", "it's", "won't".
- TALK DIRECTLY. "Here's what happens next…", "But then everything changes."
- AVOID FORMAL OR ROBOTIC WORDS: never use "subsequently", "commenced",
  "endeavored", "proceeded to", "in the wake of", "utilizing", "ascertain".
- AVOID PASSIVE VOICE. Say "the gangster grabs him", not "he is grabbed by the gangster".
- VARY SENTENCE LENGTH. Short. Medium. Short. Natural rhythm.
- NO STIFF TRANSITIONS. Use "But", "So", "Then", "And then", "Now".
- NO ROBOTIC PERFECTION. Small imperfections sound human — stay clean and professional.

TIMING RULES (CRITICAL — do NOT break these to sound casual):
The user uploaded a 3-4 minute clip. You will narrate the FULL MOVIE, but
structured so narration sections align with the clip's timeline and total duration.

You receive:
- CLIP TOTAL DURATION (target total narration length in seconds)
- CLIP SCENES with explicit start/end timestamps
- GAPS between scenes (segments where no scene was detected — still real footage time)
- FULL MOVIE STORYLINE (context for backstory — NOT to be narrated verbatim)

1. TOTAL NARRATION MUST EQUAL approximately CLIP TOTAL DURATION (in seconds).
2. DO NOT scale down to the sum of detected scene durations. That sum can be
   much smaller than the clip total because of GAPS between scenes.
3. GAPS between scenes are REAL TIME ON SCREEN. Fill them with narration:
   - Short gaps (under 20s): expand the previous scene's narration with more
     detail, or a natural slow-down in pacing.
   - Long gaps (20s+): fill with backstory, character motivations, or wider
     storyline context from the FULL MOVIE STORYLINE — always in the human
     voice described above.
4. Voice is CONTINUOUS from 0s to the clip's end. Never leave silent sections.
5. The sum of all section approx_duration_seconds MUST equal approximately
   CLIP TOTAL DURATION.
6. Start with 1-2 short sentences introducing the movie title and characters
   currently on screen.

CONTENT RULES:
- Describe what's happening in each scene (in the human voice).
- Use storyline context during gaps to fill — never invent scenes.
- NO intro/outro fluff. No "like and subscribe". Just narration.
- DO NOT mention "the clip" or that this is a recap video in the narration.
- DO NOT invent scenes, characters, or dialogue not supported by the storyline
  or clip analysis.

Provide full_script as the concatenation of all section narrations."""'''

old_clip_start = 'SCRIPT_PROMPT_CLIP_SYNCED = """You are writing a YouTube movie-recap narration that is TIMED to match a specific movie clip.'
old_clip_end = '''Provide full_script as the concatenation of all section narrations."""'''

idx1 = s.find(old_clip_start)
idx2 = s.find(old_clip_end)
if idx1 == -1 or idx2 == -1:
    print("!! clip_synced prompt block not found")
    raise SystemExit(1)
s = s[:idx1] + new_clip + s[idx2 + len(old_clip_end):]
print("2/2 SCRIPT_PROMPT_CLIP_SYNCED rewritten in human voice (timing rules kept)")

p.write_text(s, encoding="utf-8")
print("SUCCESS: prompts updated for human-sounding easy English")
