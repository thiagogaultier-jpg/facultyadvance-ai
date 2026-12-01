FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /srv

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
# The synthetic dataset travels with the image so the container is self-contained.
COPY facultyadvance_data ./facultyadvance_data

# The UF promotion documents are public to read but not ours to redistribute, so the
# repository carries the fetcher rather than copies. The image pulls them at build time.
COPY fetch_policy_corpus.py .
RUN python fetch_policy_corpus.py

# App Runner and Lightsail both route to 8080 by default.
EXPOSE 8080
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080"]
