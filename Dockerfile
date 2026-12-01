FROM python:3.11-slim
ENV PYTHONUNBUFFERED=1 DRAWINGER_DATA=/data
RUN apt-get update && apt-get install -y --no-install-recommends curl libgl1 libglib2.0-0 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN bash tools/download_models.sh
RUN useradd -m bot && mkdir -p /data && chown -R bot /data /app
USER bot
VOLUME /data
CMD ["python", "run.py"]
