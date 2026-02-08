# -*- coding: utf-8 -*-
{
    'name': 'MCP Chat',
    'version': '19.0.1.0.0',
    'category': 'Productivity',
    'summary': 'AI-powered chat interface using Gemini API and MCP integration',
    'description': """
MCP Chat - AI Assistant for Odoo
================================

Este modulo proporciona una interfaz de chat tipo Telegram para interactuar
con un asistente de IA (Gemini) integrado con Odoo a traves del protocolo MCP.

Caracteristicas:
- Interfaz de chat similar a Telegram
- Integracion con Google Gemini API
- Historial de conversaciones persistente
- Soporte para multiples sesiones de chat
- Respuestas en tiempo real

Configuracion:
- Requiere GEMINI_API_KEY en las variables de entorno
- Compatible con mcp-server-odoo para acceso a datos de Odoo
    """,
    'author': 'Development Team',
    'website': '',
    'license': 'LGPL-3',
    'depends': ['base', 'web', 'mail'],
    'data': [
        'security/ir.model.access.csv',
        'security/mcp_chat_security.xml',
        'wizard/mcp_chat_send_wizard_view.xml',
        'views/mcp_chat_views.xml',
        'views/mcp_chat_templates.xml',
        'views/mcp_chat_menus.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'mcp_chat/static/src/css/mcp_chat.css',
            'mcp_chat/static/src/js/mcp_chat.js',
            'mcp_chat/static/src/js/media_capture_widget.js',
            'mcp_chat/static/src/xml/mcp_chat_widget.xml',
            'mcp_chat/static/src/xml/media_capture_widget.xml',
        ],
    },
    'demo': [],
    'installable': True,
    'application': True,
    'auto_install': False,
    'external_dependencies': {
        'python': ['google-genai'],
    },
}
