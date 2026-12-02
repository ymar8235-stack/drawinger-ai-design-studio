FROM python:3.11-slim
ENV PYTHONUNBUFFERED=1 PORT=7860
RUN useradd -m -u 1000 bot
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY --chown=bot . .
USER bot
EXPOSE 7860
CMD ["python", "run.py"]
