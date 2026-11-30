FROM python:3.12-slim
# Bothost can mount a partial checkout over /app. Keep a complete, immutable
# application copy outside that mount, including package modules and web assets.
WORKDIR /opt/rakmarket
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=3000 PYTHONPATH=/opt/rakmarket
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY rakmarket ./rakmarket
COPY web ./web
COPY main.py .
# Ensure the in-image copy is readable by the actual unprivileged runtime
# user, even if Git's source file modes are restrictive.
RUN chmod -R a+rX /opt/rakmarket && chmod -R go-w /opt/rakmarket     && useradd --system --no-create-home rakmarket
USER rakmarket
# Test the import and full asset tree as the same user that runs the bot.
RUN python -c "from pathlib import Path; from main import source_version; assert source_version(Path('/opt/rakmarket')); from rakmarket.app import main; from rakmarket.release import RELEASE; print('RakMarket complete image:', RELEASE)"
EXPOSE 3000
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 CMD python -c "import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:'+os.getenv('PORT','3000')+'/health',timeout=3).read()" || exit 1
CMD ["python", "-u", "/opt/rakmarket/main.py"]
