# -*- coding: utf-8 -*-
from odoo import models, fields, api
from odoo.exceptions import UserError
import logging

_logger = logging.getLogger(__name__)


class McpChatSendWizard(models.TransientModel):
    """
    Wizard para enviar mensajes en el chat.
    Usa un modelo transitorio para manejar correctamente el input del usuario.
    Supports text messages and file attachments (images, PDFs, documents).
    """
    _name = 'mcp.chat.send.wizard'
    _description = 'Send Chat Message Wizard'

    session_id = fields.Many2one(
        'mcp.chat.session',
        string='Chat Session',
        required=True,
        ondelete='cascade',
    )
    message = fields.Text(
        string='Message',
        help='Type your message here',
    )
    attachment_ids = fields.Many2many(
        'ir.attachment',
        'mcp_chat_wizard_attachment_rel',
        'wizard_id',
        'attachment_id',
        string='Attachments',
        help='Attach images, PDFs, or documents to send with your message',
    )
    # Dummy field for media capture widget (voice recording, camera)
    media_capture = fields.Char(
        string='Media Capture',
        store=False,
        default='',
    )

    @api.onchange('attachment_ids')
    def _onchange_attachment_ids(self):
        """Update attachment res_model to wizard when attached"""
        for attachment in self.attachment_ids:
            if attachment.res_model != self._name:
                attachment.write({
                    'res_model': self._name,
                    'res_id': self.id or 0,
                })

    def action_send(self):
        """Envia el mensaje y cierra el wizard"""
        self.ensure_one()

        # Require at least a message or an attachment
        has_message = self.message and self.message.strip()
        has_attachments = bool(self.attachment_ids)

        if not has_message and not has_attachments:
            raise UserError("Please type a message or attach a file")

        _logger.info(f"[MCP Chat Wizard] Sending message to session {self.session_id.id} with {len(self.attachment_ids)} attachments...")

        # Prepare message content
        message_content = self.message.strip() if has_message else ""

        # If only attachments, add a default prompt
        if has_attachments and not has_message:
            message_content = "Please analyze the attached file(s)."

        # Enviar mensaje a la sesion with attachments
        result = self.session_id.send_message(
            content=message_content,
            attachment_ids=self.attachment_ids.ids if has_attachments else None
        )

        # Mostrar notificacion de exito o error
        if result.get('error'):
            notification = {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': 'Error',
                    'message': 'There was an error processing your message. Check the chat for details.',
                    'type': 'warning',
                    'sticky': False,
                }
            }
        else:
            notification = {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': 'Message Sent',
                    'message': 'Your message was sent and the AI has responded.',
                    'type': 'success',
                    'sticky': False,
                }
            }

        _logger.info(f"[MCP Chat Wizard] Message sent successfully!")

        # Recargar la vista del chat
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'mcp.chat.session',
            'res_id': self.session_id.id,
            'view_mode': 'form',
            'target': 'current',
        }
