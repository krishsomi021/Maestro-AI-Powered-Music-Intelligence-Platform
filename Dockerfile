FROM python:3.12-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Fix the model cache path so it doesn't land under the build user's $HOME — a
# non-root USER or a Session-4 runAsUser would move $HOME and silently trigger a
# runtime re-download from HuggingFace, defeating the point of baking it in.
ENV HF_HOME=/opt/models SENTENCE_TRANSFORMERS_HOME=/opt/models

# Pre-download the embedding model at build time so pods never fetch it from
# HuggingFace at runtime — removes a runtime network dependency and a cold-start
# penalty on every pod start and every HPA scale-up (Session 4).
RUN python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('all-MiniLM-L6-v2')"

COPY . .
