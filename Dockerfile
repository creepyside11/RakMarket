FROM python:3.12-slim
WORKDIR /opt/rakmarket
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=3000
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY rakmarket ./rakmarket
COPY web ./web
COPY main.py .
RUN useradd --system --no-create-home rakmarket
USER rakmarket
EXPOSE 3000
CMD ["python", "/opt/rakmarket/main.py"]
