FROM python:3.11-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 HOME=/nonexistent
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-kor tesseract-ocr-eng fonts-nanum && rm -rf /var/lib/apt/lists/*
WORKDIR /opt/engine
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && python -c "from reportlab.pdfbase.ttfonts import TTFont; f=TTFont('Nanum','/usr/share/fonts/truetype/nanum/NanumGothic.ttf'); assert all(f.face.charToGlyph.get(ord(c)) for c in '기본키')"
COPY konkuk_engine ./konkuk_engine
COPY entrypoint.py .
ENV VAULT_PATH=/data/vault RUNTIME_DIR=/data/runtime TMPDIR=/data/runtime HOST=0.0.0.0 PORT=8000 PDF_FONT_PATH=/usr/share/fonts/truetype/nanum/NanumGothic.ttf TESSERACT_CMD=/usr/bin/tesseract
USER 10001:10001
EXPOSE 8000
CMD ["python", "entrypoint.py"]
