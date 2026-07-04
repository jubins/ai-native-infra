FROM python:3.11-slim

WORKDIR /app

RUN pip install --no-cache-dir \
    google-generativeai==0.8.0 \
    pydantic==2.10.0

COPY . .

CMD ["python", "main.py"]
