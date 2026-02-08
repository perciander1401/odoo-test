# Odoo module

## Objective

- Create an Odoo module to control it interactively using an MCP.
- Provide a telegram-like chat to interact with the MCP (send voice chat, images, etc).

## Plan

- Setup an Odoo development environment using Docker Desktop.
- Use ivnvxd/mcp-server-odoo as MCP server.
- Use Gemini Pro 3.0 API as the LLM.
- Create first a simple "Hello World" module to test module creation.

## Important

- Use Powershell to run commands, avoid using legacy cmd. Create a temporal ps1 file in scripts folder and run it.
- Document the needed environment variables in the README.md.
- Use the latest stable version of Odoo (19).
- We want to target the Community Edition of Odoo.
- Investigate in the web how to create Odoo modules.
- Investigate in the web the technologies that we want to use and how to integrate them with Odoo.
