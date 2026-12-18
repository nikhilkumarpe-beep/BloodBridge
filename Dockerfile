FROM python:3.12-slim
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd -m bridge && mkdir /data && chown bridge /data
COPY run.py team.py inventory_demo.py ./
COPY portal ./portal
ENV BRIDGE_DB=/data/team.sqlite3
USER bridge
EXPOSE 8000
CMD ["waitress-serve","--listen=0.0.0.0:8000","team:app"]
