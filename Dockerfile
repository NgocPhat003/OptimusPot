FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    TIKTOKEN_CACHE_DIR=/opt/tiktoken

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    # download the tokenizer at build time, not on every run
    && python -c "import tiktoken; tiktoken.get_encoding('cl100k_base')"

COPY scraper.py uploader.py delta.py main.py ./

# run as a normal user; it only needs to write articles/ and last_run.json
RUN useradd --create-home app && chown app /app
USER app

# runs one sync and exits: 0 on success
CMD ["python", "main.py"]
