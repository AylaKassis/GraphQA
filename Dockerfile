# GraphQA in a container: Python for GraphQA, Node for running the frontend's own tests.
#   docker build -t graphqa .
#   docker run --rm -it -p 127.0.0.1:8765:8765 -v "$PWD":/workspace graphqa            # graphqa run
#   docker run --rm -it -v "$PWD":/workspace graphqa init                               # any command
FROM node:22-bookworm-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends python3 python3-venv git \
 && rm -rf /var/lib/apt/lists/*

ENV VIRTUAL_ENV=/opt/graphqa PATH=/opt/graphqa/bin:$PATH
RUN python3 -m venv $VIRTUAL_ENV
COPY pyproject.toml README.md LICENSE /src/
COPY graphqa /src/graphqa
RUN pip install --no-cache-dir /src && rm -rf /src

WORKDIR /workspace
EXPOSE 8765
# inside the container the app must listen on all interfaces; publish it only on 127.0.0.1 (see above)
ENV GRAPHQA_HOST=0.0.0.0
ENTRYPOINT ["graphqa"]
CMD ["run"]
