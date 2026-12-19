FROM python:3.12-slim
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd -m bridge && mkdir /data && chown bridge /data
COPY run.py camps.py team.py backup.py inventory_demo.py ./
COPY portal ./portal
ENV BRIDGE_DB=/data/team.sqlite3
USER bridge
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --retries=3 CMD ["python","-c","import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/readyz',timeout=4)"]
CMD ["waitress-serve","--listen=0.0.0.0:8000","team:app"]
