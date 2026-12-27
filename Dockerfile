
FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt .

RUN pip install --no-cache-dir -r requirements.txt

# Application source code
COPY src/ ./src/

# Trained machine learning models
COPY models/ ./models/

# Alembic database migration configuration
COPY alembic.ini .
COPY migrations/ ./migrations/

EXPOSE 8000

CMD ["uvicorn", "src.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
