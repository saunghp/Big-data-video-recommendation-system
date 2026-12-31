# The API, the Spark stream and the retrain. compose.prod.yml starts each one from this image.
FROM python:3.14-slim-bookworm

RUN apt-get update \
  && apt-get install -y --no-install-recommends openjdk-17-jre-headless procps tzdata \
  && rm -rf /var/lib/apt/lists/* \
  && useradd --create-home app && mkdir -p /app/output && chown app /app/output
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

USER app
# Spark's Kafka connector, the same one as in step5_stream.py. The stream has no internet
# access on the server, so it has to be here
RUN python -c "import pyspark; from pyspark.sql import SparkSession; SparkSession.builder.config('spark.jars.packages', f'org.apache.spark:spark-sql-kafka-0-10_2.13:{pyspark.__version__}').getOrCreate().stop()"

COPY *.py ./
ENV PYTHONUNBUFFERED=1 PYSPARK_SUBMIT_ARGS="--conf spark.ui.enabled=false pyspark-shell"
