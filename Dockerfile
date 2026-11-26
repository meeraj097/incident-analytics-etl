FROM python:3.12-slim AS check
WORKDIR /app
COPY src src
COPY sql sql
COPY tests tests
COPY data data
RUN python -m unittest discover -s tests

FROM python:3.12-slim
WORKDIR /app
COPY --from=check /app/src src
COPY --from=check /app/data data
COPY --from=check /app/sql sql
RUN mkdir /warehouse && chown 65534:65534 /warehouse
USER 65534:65534
ENTRYPOINT ["python","-m","src.pipeline"]
CMD ["data/incidents.csv","--db","/warehouse/incidents.db"]
