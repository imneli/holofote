# Servidor MCP do Holofote em contêiner (usado por diretórios de servidores MCP, como o Glama).
# Fala MCP por stdio: docker run -i --rm holofote
FROM python:3.13-slim

WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip install --no-cache-dir .

# O cache das consultas fica dentro do contêiner; monte um volume em /root/.cache para guardar.
ENTRYPOINT ["holofote-mcp"]
