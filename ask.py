"""Ask OptiBot a question: Gemini + the OptiBot system prompt + File Search on our store.

Google AI Studio's Playground has no File Search tool, so the assistant is
configured here through the API instead.

    python ask.py "How do I add a YouTube video?"
"""

import os
import sys

from dotenv import load_dotenv
from google.genai import types

import uploader

SYSTEM_PROMPT = """You are OptiBot, the customer-support bot for OptiSigns.com.
• Tone: helpful, factual, concise.
• Only answer using the uploaded docs.
• Max 5 bullet points; else link to the doc.
• Cite up to 3 "Article URL:" lines per reply."""

MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash")
ARTICLE_URL_PREFIX = "https://support.optisigns.com/hc/en-us/articles/"


def ask(client, store_name, question, history=()):
    """Return (answer text, URLs of the articles the answer was retrieved from).

    history: earlier turns as {"role": "user" | "model", "text": ...}, oldest
    first, so follow-up questions keep their context.
    """
    contents = [
        types.Content(role=turn["role"], parts=[types.Part(text=turn["text"])]) for turn in history
    ]
    contents.append(types.Content(role="user", parts=[types.Part(text=question)]))
    response = client.models.generate_content(
        model=MODEL,
        contents=contents,
        config=types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            tools=[types.Tool(file_search=types.FileSearch(file_search_store_names=[store_name]))],
        ),
    )
    sources = []
    grounding = response.candidates[0].grounding_metadata
    for chunk in (grounding.grounding_chunks or []) if grounding else []:
        title = chunk.retrieved_context and chunk.retrieved_context.title
        if title:
            # Document display names are the article files, `<id>-<slug>.md`.
            url = ARTICLE_URL_PREFIX + title.removesuffix(".md")
            if url not in sources:
                sources.append(url)
    return response.text, sources


if __name__ == "__main__":
    load_dotenv()
    question = " ".join(sys.argv[1:]) or "How do I add a YouTube video?"
    client = uploader.make_client()
    store = uploader.get_or_create_store(client, os.environ.get("FILE_SEARCH_STORE_NAME"))

    answer, sources = ask(client, store, question)
    print(f"Q: {question}\n")
    print(answer)
    print(f"\nRetrieved from ({MODEL}, {store}):")
    for url in sources:
        print(f"  - {url}")
