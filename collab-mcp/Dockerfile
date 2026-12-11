FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt requirements.txt
RUN pip3 install --no-cache-dir -r requirements.txt

COPY admin_client.py server.py ./

ENV MCP_HOST=0.0.0.0
ENV MCP_PORT=8080
ENV MCP_PATH=/mcp
ENV ADMIN_URL=http://admin
ENV MCP_SSL_CERTFILE=/opt/collab/certs/fullchain.pem
ENV MCP_SSL_KEYFILE=/opt/collab/certs/privkey.pem

EXPOSE 8080

CMD ["python3", "server.py"]
