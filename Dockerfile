FROM python:3.12-slim

WORKDIR /app

# Cache dependency installation separately from source changes.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 5000
CMD ["python", "run.py"]
