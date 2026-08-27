FROM apache/superset:4.1.1

USER root
COPY docker-entrypoint.sh /app/khaata-entrypoint.sh
COPY superset_config.py /app/pythonpath/superset_config.py
RUN chmod +x /app/khaata-entrypoint.sh
USER superset

ENV SUPERSET_CONFIG_PATH=/app/pythonpath/superset_config.py

ENTRYPOINT ["/app/khaata-entrypoint.sh"]
