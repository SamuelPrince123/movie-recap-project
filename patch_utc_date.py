from pathlib import Path

p = Path("backend/app/main.py")
s = p.read_text(encoding="utf-8")
changes = 0

# 1. _daily_gemini_call_count
if "def _daily_gemini_call_count(db: Session) -> int:\n    today = date.today()" in s:
    s = s.replace(
        "def _daily_gemini_call_count(db: Session) -> int:\n    today = date.today()",
        "def _daily_gemini_call_count(db: Session) -> int:\n    today = datetime.utcnow().date()",
        1,
    )
    changes += 1
    print("1/3 _daily_gemini_call_count uses UTC date")

# 2. _daily_tts_count
if "def _daily_tts_count(db: Session) -> int:\n    today = date.today()" in s:
    s = s.replace(
        "def _daily_tts_count(db: Session) -> int:\n    today = date.today()",
        "def _daily_tts_count(db: Session) -> int:\n    today = datetime.utcnow().date()",
        1,
    )
    changes += 1
    print("2/3 _daily_tts_count uses UTC date")

# 3. settings_summary
if "def settings_summary(db: Session = Depends(get_db)):\n    \"\"\"Return API configuration status, daily usage, and storage stats.\"\"\"\n    today = date.today()" in s:
    s = s.replace(
        "def settings_summary(db: Session = Depends(get_db)):\n    \"\"\"Return API configuration status, daily usage, and storage stats.\"\"\"\n    today = date.today()",
        "def settings_summary(db: Session = Depends(get_db)):\n    \"\"\"Return API configuration status, daily usage, and storage stats.\"\"\"\n    today = datetime.utcnow().date()",
        1,
    )
    changes += 1
    print("3/3 settings_summary uses UTC date")

print(f"\nTotal changes: {changes}")
if changes == 0:
    print("!! nothing changed — anchors may differ")
    raise SystemExit(1)

p.write_text(s, encoding="utf-8")

import py_compile
try:
    py_compile.compile(str(p), doraise=True)
    print("SUCCESS: UTC date used for daily counters, syntax OK")
except Exception as e:
    print(f"!! SYNTAX ERROR: {e}")
    raise SystemExit(1)
