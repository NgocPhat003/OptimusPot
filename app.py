"""Local chat UI for OptiBot: `python app.py`, then open http://127.0.0.1:8000.

The API key stays on this server; the browser only talks to /api/ask.
Listens on localhost only: there is no login or rate limit, so do not expose it.
"""

import logging
import os

from dotenv import load_dotenv
from flask import Flask, jsonify, request, send_from_directory

import ask
import uploader

MAX_QUESTION_CHARS = 1000
MAX_HISTORY_TURNS = 10  # 5 questions and answers
MAX_TURN_CHARS = 4000

log = logging.getLogger("app")
app = Flask(__name__, static_folder="static")
state = {}  # Gemini client and store, created once at startup


@app.get("/")
def index():
    return send_from_directory(app.static_folder, "index.html")


@app.post("/api/ask")
def api_ask():
    body = request.get_json(silent=True) or {}
    question = str(body.get("question", "")).strip()
    if not question or len(question) > MAX_QUESTION_CHARS:
        return jsonify(error=f"Ask a question of 1 to {MAX_QUESTION_CHARS} characters."), 400

    history = [
        {"role": turn["role"], "text": str(turn["text"])[:MAX_TURN_CHARS]}
        for turn in body.get("history", [])[-MAX_HISTORY_TURNS:]
        if isinstance(turn, dict) and turn.get("role") in ("user", "model") and turn.get("text")
    ]

    try:
        answer, sources = ask.ask(state["client"], state["store"], question, history)
    except Exception:
        log.exception("ask failed")
        return jsonify(error="OptiBot could not answer right now. Please try again."), 502
    return jsonify(answer=answer, sources=sources)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx2").setLevel(logging.WARNING)
    load_dotenv()
    state["client"] = uploader.make_client()
    state["store"] = uploader.get_or_create_store(state["client"], os.environ.get("FILE_SEARCH_STORE_NAME"))
    app.run(host="127.0.0.1", port=8000)
