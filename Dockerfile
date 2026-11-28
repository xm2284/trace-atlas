FROM python:3.12-slim AS base
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PANEL_DATA=/data
WORKDIR /app
RUN groupadd --gid 10001 panel && useradd --uid 10001 --gid panel --create-home panel && install -d -o panel -g panel /data

FROM base AS panel
COPY app/ /app/
USER panel
CMD ["python", "server.py"]

FROM base AS sherlock
RUN pip install --no-cache-dir --retries 4 --timeout 45 'sherlock-project==0.16.2'
COPY app/ /app/
USER panel
CMD ["python", "worker.py", "sherlock"]

FROM base AS aliens
RUN pip install --no-cache-dir --retries 4 --timeout 45 'aliens-eye[correlate]==2.12.0'
COPY app/ /app/
USER panel
CMD ["python", "worker.py", "aliens"]

FROM base AS maigret
RUN pip install --no-cache-dir --retries 4 --timeout 45 'maigret==0.6.7'
COPY app/ /app/
USER panel
CMD ["python", "worker.py", "maigret"]
