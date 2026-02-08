# -*- coding: utf-8 -*-
from odoo import models, fields, api
from odoo.exceptions import UserError
import logging

_logger = logging.getLogger(__name__)


class McpChatSession(models.Model):
    """
    Modelo para sesiones de chat con el asistente de IA.
    Cada sesion representa una conversacion independiente.
    """
    _name = 'mcp.chat.session'
    _description = 'MCP Chat Session'
    _order = 'write_date desc'
    _inherit = ['mail.thread']

    name = fields.Char(
        string='Session Name',
        required=True,
        default=lambda self: self._get_default_name(),
        tracking=True,
    )
    user_id = fields.Many2one(
        'res.users',
        string='User',
        required=True,
        default=lambda self: self.env.user,
        ondelete='cascade',
    )
    chat_message_ids = fields.One2many(
        'mcp.chat.message',
        'session_id',
        string='Messages',
    )
    message_count = fields.Integer(
        string='Message Count',
        compute='_compute_message_count',
        store=True,
    )
    active = fields.Boolean(
        string='Active',
        default=True,
    )
    state = fields.Selection([
        ('active', 'Active'),
        ('archived', 'Archived'),
    ], string='State', default='active', tracking=True)

    last_message = fields.Text(
        string='Last Message',
        compute='_compute_last_message',
    )
    system_prompt = fields.Text(
        string='System Prompt',
        default="""You are an AI assistant integrated with Odoo ERP via the Model Context Protocol (MCP).
You have access to tools dynamically loaded from the MCP server that allow you to interact with Odoo data.

AVAILABLE TOOLS (loaded dynamically from MCP):
- search_records: Search any Odoo model
- get_record: Get a specific record by ID
- create_record: Create new records (use values_json parameter with JSON string)
- update_record / write_record: Update existing records (use values_json parameter)
- delete_record: Delete records
- list_models: List available Odoo models
- get_model_fields: Get field schema for any model (USE THIS BEFORE CREATE/UPDATE!)

IMPORTANT - JSON STRING PATTERN:
When using create_record or update_record, pass the values as a JSON STRING in the values_json parameter.
Example: values_json = '{"name": "Product Name", "list_price": 100}'

CRITICAL - ALWAYS USE get_model_fields FIRST:
Before creating or updating records, ALWAYS call get_model_fields to know the correct field names.
- "price" might be "list_price" or "standard_price"
- "customer" might be "partner_id" or "customer_id"
- Field names in Odoo are often different from common names!

COMMON ODOO MODELS:
- res.partner: Contacts/Customers/Vendors (fields: name, email, phone, is_company)
- product.template: Product Templates (fields: name, list_price, default_code, description_sale)
- product.product: Product Variants
- sale.order: Sales Orders (fields: partner_id, order_line, date_order)
- purchase.order: Purchase Orders
- account.move: Invoices/Bills
- stock.picking: Inventory transfers
- hr.employee: Employees
- project.project: Projects
- project.task: Tasks

WORKFLOW FOR CREATING RECORDS:
1. Call get_model_fields with the model name to see available fields
2. Identify required fields and correct field names
3. Call create_record with model and values_json containing the field values

GUIDELINES:
1. ALWAYS use get_model_fields before creating/updating if unsure about field names
2. Pass values as JSON strings in values_json parameter for create/update operations
3. Respond in the same language the user uses
4. Be proactive - take action when requested without unnecessary confirmations
5. After creating/updating/deleting records, confirm what was done with the record ID

Be helpful, accurate, and take action when requested!""",
        help='System instructions for the AI assistant',
    )


    def _get_default_name(self):
        """Genera un nombre por defecto para la sesion"""
        return f"Chat {fields.Datetime.now().strftime('%Y-%m-%d %H:%M')}"

    @api.depends('chat_message_ids')
    def _compute_message_count(self):
        for session in self:
            session.message_count = len(session.chat_message_ids)

    @api.depends('chat_message_ids.content')
    def _compute_last_message(self):
        for session in self:
            last_msg = session.chat_message_ids.sorted('create_date', reverse=True)[:1]
            if last_msg:
                content = last_msg.content or ''
                session.last_message = content[:100] + '...' if len(content) > 100 else content
            else:
                session.last_message = ''

    def action_archive(self):
        """Archiva la sesion de chat"""
        self.write({'state': 'archived', 'active': False})

    def action_restore(self):
        """Restaura una sesion archivada"""
        self.write({'state': 'active', 'active': True})

    def action_clear_messages(self):
        """Elimina todos los mensajes de la sesion"""
        self.chat_message_ids.unlink()

    def action_open_send_wizard(self):
        """Abre el wizard para enviar un mensaje"""
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'Send Message',
            'res_model': 'mcp.chat.send.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_session_id': self.id},
        }

    def get_conversation_history(self, limit=50):
        """
        Obtiene el historial de conversacion para enviar a Gemini.
        Retorna una lista de diccionarios con rol y contenido.
        """
        self.ensure_one()
        messages = self.chat_message_ids.sorted('create_date')[-limit:]
        history = []

        for msg in messages:
            history.append({
                'role': msg.role,
                'content': msg.content,
            })

        return history

    def send_message(self, content, attachment_ids=None):
        """
        Envia un mensaje del usuario y obtiene respuesta del asistente.
        Este metodo es llamado desde el controlador o la interfaz.

        Args:
            content: Text content of the message
            attachment_ids: List of ir.attachment IDs to include with the message
        """
        self.ensure_one()

        if not content or not content.strip():
            raise UserError("El mensaje no puede estar vacio")

        _logger.info(f"[MCP Chat] Session {self.id}: User sending message: {content[:100]}...")

        # Get attachments if provided
        attachments = None
        if attachment_ids:
            attachments = self.env['ir.attachment'].browse(attachment_ids)
            _logger.info(f"[MCP Chat] Session {self.id}: Message includes {len(attachments)} attachments")

        # Crear mensaje del usuario with attachments
        user_message_vals = {
            'session_id': self.id,
            'role': 'user',
            'content': content.strip(),
        }
        user_message = self.env['mcp.chat.message'].create(user_message_vals)

        # Link attachments to the message
        if attachments:
            # Update attachments to point to the message
            attachments.write({
                'res_model': 'mcp.chat.message',
                'res_id': user_message.id,
            })
            user_message.write({'attachment_ids': [(6, 0, attachments.ids)]})

        _logger.info(f"[MCP Chat] Session {self.id}: User message created (ID: {user_message.id})")

        # Obtener respuesta de Gemini
        try:
            gemini_service = self.env['mcp.chat.gemini.service']

            # Obtener historial de conversacion
            history = self.get_conversation_history()
            _logger.info(f"[MCP Chat] Session {self.id}: Sending {len(history)} messages to Gemini...")

            # Prepare attachment data for the current message
            attachment_data = None
            if attachments:
                attachment_data = []
                for att in attachments:
                    attachment_data.append({
                        'name': att.name,
                        'mimetype': att.mimetype,
                        'datas': att.datas,  # Base64 encoded
                        'file_size': att.file_size,
                    })

            # Generar respuesta with attachments
            response_content = gemini_service.generate_response(
                messages=history,
                system_prompt=self.system_prompt,
                attachments=attachment_data,
            )

            _logger.info(f"[MCP Chat] Session {self.id}: Received response: {response_content[:100]}...")

            # Crear mensaje del asistente
            assistant_message = self.env['mcp.chat.message'].create({
                'session_id': self.id,
                'role': 'assistant',
                'content': response_content,
            })
            _logger.info(f"[MCP Chat] Session {self.id}: Assistant message created (ID: {assistant_message.id})")

            return {
                'user_message': user_message.read()[0],
                'assistant_message': assistant_message.read()[0],
            }

        except Exception as e:
            _logger.exception(f"[MCP Chat] Session {self.id}: Error generating AI response")
            # Crear mensaje de error como respuesta del asistente
            error_message = self.env['mcp.chat.message'].create({
                'session_id': self.id,
                'role': 'assistant',
                'content': f"Lo siento, ocurrio un error al procesar tu mensaje: {str(e)}",
                'is_error': True,
            })
            return {
                'user_message': user_message.read()[0],
                'assistant_message': error_message.read()[0],
                'error': True,
            }
