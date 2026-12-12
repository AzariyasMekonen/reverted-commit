FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

RUN pip install --no-cache-dir flask==3.0.3 && \
    useradd --system --no-create-home --uid 10001 appuser

COPY --chown=appuser:appuser app.py .

USER appuser
EXPOSE 5005

CMD ["python", "app.py"]
