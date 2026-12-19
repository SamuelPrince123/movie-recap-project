import os
from pathlib import Path
from dotenv import load_dotenv
from google import genai

load_dotenv(Path(__file__).resolve().parent / ".env")
key = os.getenv("GEMINI_API_KEY", "").strip()
model = os.getenv("GEMINI_MODEL", "gemini-3.1-flash-lite")

print("Key loaded:", bool(key), "| prefix:", key[:6] if key else "—")
print("Model:", model)

client = genai.Client(api_key=key)
resp = client.models.generate_content(model=model, contents="Reply with exactly: OK")
print("Response:", resp.text)
