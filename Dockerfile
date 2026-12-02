FROM python:3.12-slim

# Prevent Python from writing .pyc files and enable unbuffered output
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Create non-root user and group
RUN groupadd --system appuser && useradd --system --gid appuser --create-home appuser

# Install dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application source code, tests, integrity checks, config, and data
COPY --chown=appuser:appuser src/ ./src/
COPY --chown=appuser:appuser tests/ ./tests/
COPY --chown=appuser:appuser data/ ./data/
COPY --chown=appuser:appuser pytest.ini check_integrity.py evaluate.py ./

RUN chown appuser:appuser /app

USER appuser

# Default execution command
CMD ["python", "evaluate.py"]
