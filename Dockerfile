FROM python:3.13-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY src src
COPY reports/strategy_ranking.json reports/net_target_ranking.json reports/net_model_registry.json reports/regime_stress.json reports/
COPY config.toml .
CMD ["python", "-m", "src.main"]
