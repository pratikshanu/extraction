# Stage 1: Build stage for installing dependencies
FROM python:3.9-slim as builder

# Install system dependencies for PyMuPDF, Tesseract, and LibreOffice
RUN apt-get update && \
    apt-get install -y --no-install-recommends \
        tesseract-ocr \
        tesseract-ocr-eng \
        poppler-utils \
        libglib2.0-0 \
        libsm6 \
        libxrender1 \
        libxext6 \
        procps \
        unoconv \
        libreoffice-writer && \
    apt-get clean && \
    rm -rf /var/lib/apt/lists/*

# Set the working directory
WORKDIR /app

# Copy requirements.txt and install Python packages
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Stage 2: Final lightweight image
FROM python:3.9-slim

# Copy system dependencies from the builder stage
COPY --from=builder /usr/bin/tesseract /usr/bin/tesseract
COPY --from=builder /usr/share/tesseract-ocr /usr/share/tesseract-ocr
COPY --from=builder /usr/lib/x86_64-linux-gnu /usr/lib/x86_64-linux-gnu
COPY --from=builder /usr/lib/poppler /usr/lib/poppler
COPY --from=builder /usr/bin/python3 /usr/bin/python3
COPY --from=builder /usr/bin/unoconv /usr/bin/unoconv
COPY --from=builder /usr/lib/libreoffice /usr/lib/libreoffice
COPY --from=builder /usr/local/lib/python3.9 /usr/local/lib/python3.9

# Set the working directory
WORKDIR /app

# Copy the application code from the builder stage
COPY --from=builder /app /app

# Expose the port the API will run on
EXPOSE 5000

# Set environment variables for the subprocess to find the Mistral service
ENV MISTRAL_API_URL="http://mistral-llm-api:8000/v1/chat/completions"
ENV MODEL_FOR_EXTRACTION="mistralai/Mistral-Small-3.2-24B-Instruct-2506"

# Command to run the API using Gunicorn and Uvicorn workers
CMD ["gunicorn", "-w", "3", "--bind", "0.0.0.0:5000", "-k", "uvicorn.workers.UvicornWorker", "main:app"]
