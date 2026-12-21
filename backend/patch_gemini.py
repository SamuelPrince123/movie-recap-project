from pathlib import Path

module_files = [
    "backend/app/gemini_analysis.py",
    "backend/app/comparison.py",
    "backend/app/storyline.py",
    "backend/app/script_generator.py",
]

for f in module_files:
    p = Path(f)
    s = p.read_text(encoding="utf-8")
    before = s
    s = s.replace(
        "from google import genai\n",
        "from backend.app.gemini_client import generate_content, get_client\n",
    )
    s = s.replace(
        "client = genai.Client(api_key=GEMINI_API_KEY)",
        "client = get_client()",
    )
    s = s.replace(
        "response = client.models.generate_content(\n        model=GEMINI_MODEL,",
        "response = generate_content(",
    )
    if s == before:
        print(f"!! NO CHANGE: {f}")
    else:
        p.write_text(s, encoding="utf-8")
        print(f"patched {f}")

p = Path("backend/app/main.py")
s = p.read_text(encoding="utf-8")
before = s
s = s.replace(
    'if "429" in msg or "quota" in msg.lower() or "rate limit" in msg.lower():',
    'if "503" in msg or "unavailable" in msg.lower():\n'
    '            raise HTTPException(503, "Gemini is temporarily overloaded. Please try again in a minute.")\n'
    '        if "429" in msg or "quota" in msg.lower() or "rate limit" in msg.lower():',
)
if s == before:
    print("!! NO CHANGE: backend/app/main.py")
else:
    p.write_text(s, encoding="utf-8")
    print("patched backend/app/main.py")
