FROM python:3.14-slim
RUN apt-get update && apt-get install -y --no-install-recommends git curl ca-certificates poppler-utils socat && rm -rf /var/lib/apt/lists/*
ADD hermes.tar /hermes/
RUN pip install --no-cache-dir -e "/hermes[anthropic]" reportlab
RUN pip install --no-cache-dir "pillow>=12,<14" fonttools==4.69.1
COPY worker.py handwriting.py /
USER 10001
WORKDIR /tmp
ENV HOME=/tmp HTTPS_PROXY=http://127.0.0.1:8899 https_proxy=http://127.0.0.1:8899 NO_PROXY=127.0.0.1,localhost
CMD ["python","/worker.py"]
