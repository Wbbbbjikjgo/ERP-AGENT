FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY src ./src
COPY conftest.py ./

EXPOSE 8000
CMD ["uvicorn", "src.api_view.web_main:app", "--host", "0.0.0.0", "--port", "8000"]
