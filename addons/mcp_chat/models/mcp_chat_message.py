# -*- coding: utf-8 -*-
from odoo import models, fields, api
import html


class McpChatMessage(models.Model):
    """
    Modelo para mensajes individuales en una sesion de chat.
    Cada mensaje tiene un rol (user/assistant) y contenido.
    """
    _name = 'mcp.chat.message'
    _description = 'MCP Chat Message'
    _order = 'create_date asc'

    session_id = fields.Many2one(
        'mcp.chat.session',
        string='Chat Session',
        required=True,
        ondelete='cascade',
        index=True,
    )
    role = fields.Selection([
        ('user', 'User'),
        ('assistant', 'Assistant'),
        ('system', 'System'),
    ], string='Role', required=True, default='user')

    content = fields.Text(
        string='Content',
        required=True,
    )
    content_html = fields.Html(
        string='Content HTML',
        compute='_compute_content_html',
        sanitize=True,
        sanitize_tags=True,
        sanitize_attributes=True,
        sanitize_style=True,
        strip_style=False,
        strip_classes=False,
    )
    is_error = fields.Boolean(
        string='Is Error',
        default=False,
        help='Indica si este mensaje es un mensaje de error',
    )
    attachment_ids = fields.Many2many(
        'ir.attachment',
        'mcp_chat_message_attachment_rel',
        'message_id',
        'attachment_id',
        string='Attachments',
    )
    tokens_used = fields.Integer(
        string='Tokens Used',
        help='Numero de tokens utilizados en esta respuesta',
    )
    processing_time = fields.Float(
        string='Processing Time (s)',
        help='Tiempo de procesamiento en segundos',
    )

    @api.depends('content')
    def _compute_content_html(self):
        """
        Convierte el contenido a HTML para mostrar en la interfaz.
        Preserva saltos de linea y formatea bloques de codigo.
        """
        for message in self:
            if not message.content:
                message.content_html = ''
                continue

            # Escapar HTML
            content = html.escape(message.content)

            # Convertir bloques de codigo (```)
            lines = content.split('\n')
            in_code_block = False
            html_lines = []

            for line in lines:
                if line.strip().startswith('```'):
                    if in_code_block:
                        html_lines.append('</code></pre>')
                        in_code_block = False
                    else:
                        lang = line.strip()[3:] or 'text'
                        html_lines.append(f'<pre class="mcp-code-block" data-lang="{lang}"><code>')
                        in_code_block = True
                else:
                    if in_code_block:
                        html_lines.append(line)
                    else:
                        # Convertir codigo inline (`code`)
                        import re
                        line = re.sub(
                            r'`([^`]+)`',
                            r'<code class="mcp-inline-code">\1</code>',
                            line
                        )
                        # Convertir **negrita**
                        line = re.sub(
                            r'\*\*([^*]+)\*\*',
                            r'<strong>\1</strong>',
                            line
                        )
                        # Convertir *cursiva*
                        line = re.sub(
                            r'\*([^*]+)\*',
                            r'<em>\1</em>',
                            line
                        )
                        html_lines.append(line)

            # Cerrar bloque de codigo si quedo abierto
            if in_code_block:
                html_lines.append('</code></pre>')

            # Unir lineas con <br> excepto dentro de bloques de codigo
            result = '<br/>'.join(html_lines)

            message.content_html = result

    def get_role_display(self):
        """Retorna el nombre para mostrar del rol"""
        self.ensure_one()
        if self.role == 'user':
            return self.session_id.user_id.name or 'Usuario'
        elif self.role == 'assistant':
            return 'Asistente IA'
        else:
            return 'Sistema'
