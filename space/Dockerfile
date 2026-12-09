# Hugging Face Space (free CPU) for AuditGuard-Adapt: Ollama + the 4-bit GGUF + the stdlib web app.
FROM ollama/ollama:latest

RUN apt-get update && apt-get install -y --no-install-recommends python3 python3-pip ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && (pip3 install --no-cache-dir "pydantic>=2.6" || pip3 install --no-cache-dir --break-system-packages "pydantic>=2.6")

# Spaces run the container as uid 1000
RUN useradd -m -u 1000 user || true
USER 1000
ENV HOME=/home/user \
    OLLAMA_MODELS=/home/user/models \
    OLLAMA_HOST=127.0.0.1:11434 \
    OLLAMA_KEEP_ALIVE=24h \
    MODEL=hf.co/boinisaitej/auditguard-adapt-4b-GGUF
WORKDIR /home/user/app

# bake the model into the image so the Space starts without a 2.7 GB download
RUN (ollama serve > /tmp/ollama-build.log 2>&1 &) \
    && for i in $(seq 1 30); do ollama list >/dev/null 2>&1 && break; sleep 1; done \
    && ollama pull "$MODEL"

COPY --chown=1000 . .
EXPOSE 7860
ENTRYPOINT []
CMD ["bash", "start.sh"]
