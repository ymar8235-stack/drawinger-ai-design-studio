FROM python:3.11-slim
ENV PYTHONUNBUFFERED=1 DRAWINGER_DATA=/data PORT=7860 \
    DRAWINGER_WORK_MAX_SIDE=1280 DRAWINGER_MAX_TRACE_SIDE=800 DRAWINGER_LOW_MEM=1
RUN apt-get update && apt-get install -y --no-install-recommends curl libgl1 libglib2.0-0 libegl1 libgles2 libopengl0 && rm -rf /var/lib/apt/lists/*
RUN useradd -m -u 1000 bot && mkdir -p /data && chown bot /data
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY --chown=bot . .
RUN mkdir -p engines/cat2/models && chown -R bot engines/cat2/models
USER bot
RUN bash tools/download_models.sh
EXPOSE 7860
CMD ["python", "run.py"]
