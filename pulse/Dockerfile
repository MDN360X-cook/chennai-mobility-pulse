# Build:  docker build -t chennai-mobility-pulse pulse
# Run:    see DEPLOY.md. One container only: the scheduler and SQLite live inside the process.
FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN useradd --system --uid 10001 pulse && mkdir /data && chown pulse /data
USER pulse
ENV PULSE_HOST=0.0.0.0 PULSE_PORT=8000 PULSE_DB=/data/pulse.db PYTHONUNBUFFERED=1
VOLUME /data
EXPOSE 8000
HEALTHCHECK --interval=60s --timeout=10s --start-period=60s CMD ["python", "-c", "import os, urllib.request as u; u.urlopen('http://127.0.0.1:' + os.environ['PULSE_PORT'] + '/healthz', timeout=8)"]
CMD ["python", "serve.py"]
