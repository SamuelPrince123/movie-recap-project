from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI(title="Movie Recap Studio API", version="0.1.0")

# Allow the GitHub Pages frontend to call this backend
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # we'll restrict this later
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
def root():
    return {"message": "Movie Recap Studio API is running"}


@app.get("/api/health")
def health():
    return {"status": "ok", "version": "0.1.0"}
