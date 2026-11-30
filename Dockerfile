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
RUN python -c "from rakmarket.app import main; from rakmarket.release import RELEASE; print('RakMarket complete image:', RELEASE)"
RUN useradd --system --no-create-home rakmarket
USER rakmarket
EXPOSE 3000
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 CMD python -c "import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:'+os.getenv('PORT','3000')+'/health',timeout=3).read()" || exit 1
CMD ["python", "-u", "/opt/rakmarket/main.py"]
