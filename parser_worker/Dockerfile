FROM python:3.11-slim
RUN pip install --no-cache-dir 'pypdf>=7.1.1,<8' 'defusedxml>=0.7.1,<1' \
    && install -d -m 0700 -o 10001 -g 10001 /run/parser
WORKDIR /srv
COPY *.py parser_worker/
USER 10001:10001
CMD ["python", "-B", "-m", "parser_worker.server"]
