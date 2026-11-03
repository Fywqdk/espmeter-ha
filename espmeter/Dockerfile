ARG BUILD_FROM=ghcr.io/home-assistant/amd64-base-debian:bookworm
FROM ${BUILD_FROM}

RUN apt-get update \
    && apt-get install -y --no-install-recommends python3 python3-venv libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

ENV VIRTUAL_ENV=/opt/venv \
    PATH="/opt/venv/bin:$PATH" \
    EASYOCR_MODEL_DIR=/opt/easyocr \
    PYTHONUNBUFFERED=1
# Debian's pip is too old for the PyTorch package index
RUN python3 -m venv /opt/venv && pip install --no-cache-dir --upgrade pip

# CPU-only torch - the default (CUDA) build is several GB larger
RUN pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu \
    torch==2.5.1 torchvision==0.20.1

COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt

# Download the OCR model at build time, so the app works offline
RUN python -c "import easyocr; easyocr.Reader(['en'], gpu=False, detector=False, verbose=False, model_storage_directory='/opt/easyocr')"

COPY app/ /app/
COPY run.sh /run.sh
RUN chmod a+x /run.sh

CMD ["/run.sh"]
