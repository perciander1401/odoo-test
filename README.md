# Odoo 19 MCP Integration Project

This project sets up an Odoo 19 development environment with MCP (Model Context Protocol) integration for AI-assisted interaction. It uses [ivnvxd/mcp-server-odoo](https://github.com/ivnvxd/mcp-server-odoo) as the MCP server and Google Gemini API as the LLM.

## Architecture

```
┌──────────────────────────────────────────────────────────────────────┐
│                         Docker Network                                │
│                                                                       │
│  ┌─────────────┐    ┌─────────────────┐    ┌─────────────────────┐  │
│  │  PostgreSQL │◄───│     Odoo 19     │◄───│   MCP Server Odoo   │  │
│  │    (db)     │    │     (odoo)      │    │   (mcp-server)      │  │
│  │             │    │                 │    │                     │  │
│  │  Port: 5432 │    │  Port: 8069     │    │  Port: 8000         │  │
│  └─────────────┘    └────────┬────────┘    └─────────────────────┘  │
│                              │                       ▲               │
│                              │                       │               │
│                              ▼                       │               │
│                    ┌─────────────────┐               │               │
│                    │  MCP Chat Module │───────────────┘               │
│                    │  (Gemini API)   │                               │
│                    └─────────────────┘                               │
└──────────────────────────────────────────────────────────────────────┘
                              │
                              ▼
                    ┌─────────────────┐
                    │   Gemini API    │
                    │   (External)    │
                    └─────────────────┘
```

## Prerequisites

- [Docker Desktop](https://www.docker.com/products/docker-desktop/) installed and running
- PowerShell 5.1 or later
- Google Gemini API key

## Quick Start

### 1. Configure Environment Variables

Copy the example environment file and set your Gemini API key:

```powershell
copy .env.example .env
# Edit .env and set GEMINI_API_KEY=your-api-key
```

### 2. Build and Start the Environment

```powershell
# Build the Docker images (first time or after Dockerfile changes)
docker-compose build

# Start all services
docker-compose up -d
```

Or use the PowerShell script:
```powershell
.\scripts\start-odoo.ps1
```

### 3. Access Odoo

- **URL**: http://localhost:8069
- **Default Master Password**: `admin`
- **Default Admin User**: `admin` / `admin`

### 4. Create a Database

On first access, you'll be prompted to create a database:
1. Set your master password
2. Enter a database name: `odoo`
3. Set admin email and password
4. Click "Create Database"

### 5. Install the MCP Chat Module

1. Go to **Apps** menu
2. Click **Update Apps List** (enable Developer Mode first: Settings > Activate Developer Mode)
3. Remove the "Apps" filter in the search bar
4. Search for "MCP Chat"
5. Click **Install**

## Environment Variables

### Required Variables (.env file)

| Variable | Required | Description |
|----------|----------|-------------|
| `GEMINI_API_KEY` | Yes | Google Gemini API key from [AI Studio](https://aistudio.google.com/apikey) |

### Docker Services Configuration

The following are pre-configured in `docker-compose.yml`:

| Service | Variable | Value | Description |
|---------|----------|-------|-------------|
| db | `POSTGRES_USER` | `odoo` | PostgreSQL user |
| db | `POSTGRES_PASSWORD` | `odoo` | PostgreSQL password |
| odoo | `MCP_SERVER_URL` | `http://mcp-server:8000/mcp/` | MCP server endpoint |
| mcp-server | `ODOO_URL` | `http://odoo:8069` | Odoo URL for MCP server |
| mcp-server | `ODOO_USER` | `admin` | Odoo admin username |
| mcp-server | `ODOO_PASSWORD` | `admin` | Odoo admin password |
| mcp-server | `ODOO_DB` | `odoo` | Odoo database name |
| mcp-server | `ODOO_YOLO` | `true` | Development mode (full access) |

## Project Structure

```
Odoo/
├── addons/                 # Custom Odoo modules
│   ├── hello_world/        # Example Hello World module
│   └── mcp_chat/           # MCP AI Chat module
│       ├── controllers/    # API endpoints
│       ├── models/         # Session, Message, Gemini Service
│       ├── views/          # UI views
│       ├── wizard/         # Send message wizard
│       ├── security/       # Access control rules
│       └── __manifest__.py
├── config/                 # Odoo configuration
│   └── odoo.conf
├── scripts/                # PowerShell scripts
├── docker-compose.yml      # Docker services (Odoo, PostgreSQL, MCP Server)
├── Dockerfile              # Custom Odoo image with dependencies
├── .env                    # Environment variables (create from .env.example)
└── README.md
```

## Docker Services

| Service | Container | Port | Description |
|---------|-----------|------|-------------|
| db | odoo19-db | 5432 (internal) | PostgreSQL 16 database |
| odoo | odoo19-web | 8069, 8072 | Odoo 19 web application |
| mcp-server | odoo19-mcp-server | 8000 | MCP Server for Odoo |

## MCP Server Integration

The project uses [ivnvxd/mcp-server-odoo](https://github.com/ivnvxd/mcp-server-odoo) running as a Docker service with HTTP transport. This provides:

### Available Tools (from MCP Server)

- **search_records**: Search for records in any Odoo model
- **get_record**: Get details of a specific record by ID
- **create_record**: Create new records
- **update_record**: Update existing records
- **delete_record**: Delete records
- **browse_records**: Browse multiple records
- **count_records**: Count records matching criteria
- **get_model_fields**: Get field information for a model
- **list_models**: List available Odoo models

### YOLO Mode

The MCP server runs in YOLO mode for development:
- `ODOO_YOLO=true` - Full access to create, update, delete records
- `ODOO_YOLO=read` - Read-only access

**Warning**: Never use YOLO mode in production!

## MCP Chat Module

The MCP Chat module provides an AI-powered chat interface that:

1. Connects to the MCP server to get available tools
2. Uses Google Gemini API (Gemini 3 Pro by default) for natural language understanding
3. Executes tool calls through the MCP server
4. Responds to user queries with Odoo data

### Features

- Chat interface with message history
- Dynamic tool discovery from MCP server
- Fallback tools if MCP server is unavailable
- Multiple Gemini model support

### Usage

1. Navigate to **MCP Chat** in the main menu
2. Click **New** to create a chat session
3. Click **Send Message** to start chatting
4. Ask questions like:
   - "How many contacts do I have?"
   - "Create a product called 'Test Widget' with price 29.99"
   - "List all products"
   - "Search for customers named John"

## PowerShell Scripts

| Script | Description |
|--------|-------------|
| `scripts\start-odoo.ps1` | Start the Docker environment |
| `scripts\stop-odoo.ps1` | Stop the Docker environment |
| `scripts\restart-odoo.ps1` | Restart the Docker environment |
| `scripts\logs-odoo.ps1` | View Odoo container logs |

## Troubleshooting

### MCP Server Connection Issues

Check if the MCP server is running:
```powershell
docker-compose logs mcp-server
```

The MCP server needs Odoo to be fully started first. If it fails to connect, restart it:
```powershell
docker-compose restart mcp-server
```

### Module Not Appearing

1. Enable Developer Mode: Settings > Activate Developer Mode
2. Update Apps List: Apps > Update Apps List
3. Remove "Apps" filter when searching

### Docker Build Issues

Rebuild the images:
```powershell
docker-compose build --no-cache
docker-compose up -d
```

### View Logs

```powershell
# All services
docker-compose logs -f

# Specific service
docker-compose logs -f odoo
docker-compose logs -f mcp-server
```

## Resources

- [Odoo 19 Documentation](https://www.odoo.com/documentation/19.0/)
- [MCP Server for Odoo (ivnvxd)](https://github.com/ivnvxd/mcp-server-odoo)
- [Model Context Protocol](https://modelcontextprotocol.io/)
- [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk)
- [Google Gemini API](https://ai.google.dev/docs)

## License

This project is for development and educational purposes.
