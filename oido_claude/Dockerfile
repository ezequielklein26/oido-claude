FROM ubuntu:24.04 AS armado
RUN apt-get update && apt-get install -y --no-install-recommends curl ca-certificates python3-venv \
 && python3 -m venv /piezas
COPY piezas.txt /
RUN /piezas/bin/pip install --no-cache-dir --only-binary=:all: -r /piezas.txt
RUN mkdir -p /modelos/whisper && cd /modelos/whisper \
 && for f in config.json model.bin tokenizer.json vocabulary.txt; do \
      curl -fsSL --retry 5 -o $f https://huggingface.co/Systran/faster-whisper-small/resolve/main/$f || exit 1; done

FROM ubuntu:24.04
ARG BUILD_VERSION=dev
ARG BUILD_ARCH=amd64
LABEL io.hass.version="${BUILD_VERSION}" io.hass.type="app" io.hass.arch="${BUILD_ARCH}"
RUN apt-get update && apt-get install -y --no-install-recommends python3 ca-certificates libportaudio2 libasound2-plugins libgomp1 \
 && rm -rf /var/lib/apt/lists/*
COPY --from=armado /modelos /modelos
COPY --from=armado /piezas /piezas
COPY oido.py claude.py principal.py pagina.html /app/
ENV WHISPER=/modelos/whisper HF_HUB_OFFLINE=1 HA_URL=http://supervisor/core PYTHONUNBUFFERED=1
CMD ["/piezas/bin/python", "/app/principal.py"]
