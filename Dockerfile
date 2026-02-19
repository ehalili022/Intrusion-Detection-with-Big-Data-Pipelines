FROM python:3.12-slim

WORKDIR /app

# db and templates needed at runtime
COPY db /db
COPY app/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app/ ./
COPY templates/ ./templates/
COPY scripts/ /scripts/

ENV PYTHONUNBUFFERED=1
EXPOSE 8000
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
