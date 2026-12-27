FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
# Never copy runtime state, photos, or extra files into the image.
COPY run.sh server.py delivery.py album.py setup_ui.py gallery.py icon.png ./
ENTRYPOINT ["/bin/sh", "/app/run.sh"]
