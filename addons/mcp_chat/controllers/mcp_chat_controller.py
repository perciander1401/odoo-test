# -*- coding: utf-8 -*-
from odoo import http
from odoo.http import request
import json
import logging
import base64
import os

_logger = logging.getLogger(__name__)

# Allowed MIME type prefixes/values for file uploads
ALLOWED_MIME_PREFIXES = ('image/', 'audio/')
ALLOWED_MIME_TYPES = {
    'application/pdf',
    'text/plain',
    'text/csv',
    'application/json',
    'application/xml',
}

# Max base64 size (~27MB base64 = ~20MB decoded)
MAX_UPLOAD_SIZE_B64 = 27 * 1024 * 1024


def _is_mime_allowed(mime_type):
    """Check if a MIME type is in the upload whitelist."""
    if not mime_type:
        return False
    mime_lower = mime_type.lower()
    if mime_lower in ALLOWED_MIME_TYPES:
        return True
    return any(mime_lower.startswith(prefix) for prefix in ALLOWED_MIME_PREFIXES)


def _sanitize_filename(filename):
    """Sanitize a filename: strip path components, limit length."""
    if not filename:
        return 'unnamed'
    safe = os.path.basename(filename)
    if not safe:
        return 'unnamed'
    return safe[:255]


class McpChatController(http.Controller):
    """
    Controlador para manejar las peticiones AJAX del chat.
    Proporciona endpoints para enviar mensajes y obtener respuestas.
    """

    @http.route('/mcp_chat/send_message', type='json', auth='user', methods=['POST'])
    def send_message(self, session_id, content, attachment_ids=None, **kwargs):
        """
        Endpoint para enviar un mensaje y obtener respuesta del asistente.

        Args:
            session_id: ID de la sesion de chat
            content: Contenido del mensaje
            attachment_ids: Optional list of attachment IDs to include

        Returns:
            dict: Contiene los mensajes del usuario y del asistente
        """
        try:
            session = request.env['mcp.chat.session'].browse(int(session_id))

            if not session.exists():
                return {'error': 'Session not found'}

            if session.user_id.id != request.env.user.id:
                return {'error': 'Access denied'}

            result = session.send_message(content, attachment_ids=attachment_ids)

            return {
                'success': True,
                'user_message': result.get('user_message'),
                'assistant_message': result.get('assistant_message'),
            }

        except Exception as e:
            _logger.exception("Error in send_message")
            return {
                'success': False,
                'error': 'An internal error occurred while sending the message.',
            }

    @http.route('/mcp_chat/upload_attachment', type='json', auth='user', methods=['POST'])
    def upload_attachment(self, file_data=None, file_name=None, file_type=None, session_id=None, **kwargs):
        """
        Endpoint para subir archivos adjuntos via JSON (base64 encoded).

        Args:
            file_data: Base64 encoded file content
            file_name: Original file name
            file_type: MIME type of the file
            session_id: Session ID to associate the attachment with

        Returns:
            dict: Attachment info
        """
        try:
            if not file_data:
                return {'success': False, 'error': 'No file data provided'}

            if not file_name:
                return {'success': False, 'error': 'No file name provided'}

            # Validate MIME type
            if not _is_mime_allowed(file_type):
                return {
                    'success': False,
                    'error': 'File type not allowed. Accepted: images, audio, PDF, plain text, CSV, JSON, XML.',
                }

            # Sanitize filename
            safe_name = _sanitize_filename(file_name)

            # Server-side size limit (base64 length)
            if len(file_data) > MAX_UPLOAD_SIZE_B64:
                return {'success': False, 'error': 'File too large. Maximum size is 20MB.'}

            # Verify session ownership
            if session_id:
                session = request.env['mcp.chat.session'].browse(int(session_id))
                if not session.exists():
                    return {'success': False, 'error': 'Session not found'}
                if session.user_id.id != request.env.user.id:
                    return {'success': False, 'error': 'Access denied'}

            # Create attachment
            attachment = request.env['ir.attachment'].create({
                'name': safe_name,
                'datas': file_data,  # Already base64 encoded
                'res_model': 'mcp.chat.session',
                'res_id': int(session_id) if session_id else 0,
                'mimetype': file_type or 'application/octet-stream',
            })

            return {
                'success': True,
                'attachment': {
                    'id': attachment.id,
                    'name': attachment.name,
                    'mimetype': attachment.mimetype,
                    'file_size': attachment.file_size,
                },
            }

        except Exception as e:
            _logger.exception("Error in upload_attachment")
            return {
                'success': False,
                'error': 'An internal error occurred while uploading the file.',
            }

    @http.route('/mcp_chat/get_messages', type='json', auth='user', methods=['POST'])
    def get_messages(self, session_id, offset=0, limit=50, **kwargs):
        """
        Obtiene los mensajes de una sesion de chat.

        Args:
            session_id: ID de la sesion de chat
            offset: Numero de mensajes a saltar
            limit: Numero maximo de mensajes a retornar

        Returns:
            list: Lista de mensajes
        """
        try:
            session = request.env['mcp.chat.session'].browse(int(session_id))

            if not session.exists():
                return {'error': 'Session not found'}

            if session.user_id.id != request.env.user.id:
                return {'error': 'Access denied'}

            messages = session.chat_message_ids.sorted('create_date')[offset:offset + limit]

            return {
                'success': True,
                'messages': [
                    {
                        'id': msg.id,
                        'role': msg.role,
                        'content': msg.content,
                        'content_html': msg.content_html,
                        'is_error': msg.is_error,
                        'create_date': msg.create_date.isoformat() if msg.create_date else None,
                        'attachments': [
                            {
                                'id': att.id,
                                'name': att.name,
                                'mimetype': att.mimetype,
                                'file_size': att.file_size,
                                'url': f'/web/content/{att.id}?download=true',
                            }
                            for att in msg.attachment_ids
                        ],
                    }
                    for msg in messages
                ],
                'total': len(session.chat_message_ids),
            }

        except Exception as e:
            _logger.exception("Error in get_messages")
            return {
                'success': False,
                'error': 'An internal error occurred while retrieving messages.',
            }

    @http.route('/mcp_chat/create_session', type='json', auth='user', methods=['POST'])
    def create_session(self, name=None, system_prompt=None, **kwargs):
        """
        Crea una nueva sesion de chat.

        Args:
            name: Nombre de la sesion (opcional)
            system_prompt: Prompt del sistema (opcional)

        Returns:
            dict: Informacion de la sesion creada
        """
        try:
            values = {
                'user_id': request.env.user.id,
            }

            if name:
                values['name'] = name

            if system_prompt:
                values['system_prompt'] = system_prompt

            session = request.env['mcp.chat.session'].create(values)

            return {
                'success': True,
                'session': {
                    'id': session.id,
                    'name': session.name,
                    'state': session.state,
                },
            }

        except Exception as e:
            _logger.exception("Error in create_session")
            return {
                'success': False,
                'error': 'An internal error occurred while creating the session.',
            }

    @http.route('/mcp_chat/get_sessions', type='json', auth='user', methods=['POST'])
    def get_sessions(self, **kwargs):
        """
        Obtiene todas las sesiones del usuario actual.

        Returns:
            list: Lista de sesiones
        """
        try:
            sessions = request.env['mcp.chat.session'].search([
                ('user_id', '=', request.env.user.id),
                ('state', '=', 'active'),
            ], order='write_date desc')

            return {
                'success': True,
                'sessions': [
                    {
                        'id': session.id,
                        'name': session.name,
                        'message_count': session.message_count,
                        'last_message': session.last_message,
                        'write_date': session.write_date.isoformat() if session.write_date else None,
                    }
                    for session in sessions
                ],
            }

        except Exception as e:
            _logger.exception("Error in get_sessions")
            return {
                'success': False,
                'error': 'An internal error occurred while retrieving sessions.',
            }

    @http.route('/mcp_chat/test_connection', type='json', auth='user', methods=['POST'])
    def test_connection(self, **kwargs):
        """
        Prueba la conexion con Gemini API.

        Returns:
            dict: Estado de la conexion
        """
        try:
            gemini_service = request.env['mcp.chat.gemini.service']
            is_connected = gemini_service.test_connection()

            return {
                'success': True,
                'connected': is_connected,
            }

        except Exception as e:
            _logger.exception("Error in test_connection")
            return {
                'success': False,
                'connected': False,
                'error': 'An internal error occurred while testing the connection.',
            }

    @http.route('/mcp_chat/clear_session', type='json', auth='user', methods=['POST'])
    def clear_session(self, session_id, **kwargs):
        """
        Elimina todos los mensajes de una sesion.

        Args:
            session_id: ID de la sesion de chat

        Returns:
            dict: Resultado de la operacion
        """
        try:
            session = request.env['mcp.chat.session'].browse(int(session_id))

            if not session.exists():
                return {'error': 'Session not found'}

            if session.user_id.id != request.env.user.id:
                return {'error': 'Access denied'}

            session.action_clear_messages()

            return {
                'success': True,
            }

        except Exception as e:
            _logger.exception("Error in clear_session")
            return {
                'success': False,
                'error': 'An internal error occurred while clearing the session.',
            }
