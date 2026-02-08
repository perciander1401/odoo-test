# Dockerfile para Odoo 19 con dependencias adicionales
FROM odoo:19

USER root

# Instalar python3-venv para poder crear entornos virtuales
RUN apt-get update && \
    apt-get install -y --no-install-recommends python3-venv curl && \
    rm -rf /var/lib/apt/lists/*

# Crear entorno virtual para dependencias adicionales
RUN python3 -m venv /opt/odoo-venv

# Instalar dependencias de Python en el venv
# - google-genai: SDK de Gemini API
# - openai: SDK de OpenAI (compatible con DeepSeek API)
# - mcp: SDK de Model Context Protocol para comunicarse con MCP servers
# - httpx: Cliente HTTP async para el transporte HTTP de MCP
RUN /opt/odoo-venv/bin/pip install --no-cache-dir --upgrade pip && \
    /opt/odoo-venv/bin/pip install --no-cache-dir \
        google-genai \
        openai \
        mcp \
        httpx

# Agregar el venv al PYTHONPATH de Odoo
ENV PYTHONPATH="/opt/odoo-venv/lib/python3.12/site-packages:${PYTHONPATH}"

USER odoo
