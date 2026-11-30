FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=3000
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
# Bothost mounts the latest Git checkout at /app. Run the Python source
# directly from this directory, also supporting standalone Docker deployments.
COPY rakmarket ./rakmarket
COPY web ./web
COPY main.py .
RUN python -c "from rakmarket.release import RELEASE; print('RakMarket release:', RELEASE)"
RUN useradd --system --no-create-home rakmarket
USER rakmarket
EXPOSE 3000
CMD ["python", "/app/main.py"]
