FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY resume_matcher/ resume_matcher/
COPY sample_data/ sample_data/
COPY app.py .

RUN useradd --create-home appuser
USER appuser

EXPOSE 8000 8501

# API by default. For the UI, override the command:
#   docker run -p 8501:8501 resume-matcher streamlit run app.py --server.address 0.0.0.0
CMD ["uvicorn", "resume_matcher.api:app", "--host", "0.0.0.0", "--port", "8000"]
