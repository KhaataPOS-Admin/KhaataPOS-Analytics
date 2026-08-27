FROM apache/superset:4.1.1

USER root
COPY docker-entrypoint.sh /app/khaata-entrypoint.sh
COPY superset_config.py bootstrap_daily_dashboard.py /app/pythonpath/
RUN chmod +x /app/khaata-entrypoint.sh \
  && pip install --no-cache-dir "psycopg2-binary>=2.9,<3" "clickhouse-connect>=0.8,<1"
USER superset

ENV SUPERSET_CONFIG_PATH=/app/pythonpath/superset_config.py

ENTRYPOINT ["/app/khaata-entrypoint.sh"]
