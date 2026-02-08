# -*- coding: utf-8 -*-
from odoo import models, api
from odoo.exceptions import UserError
import logging
import os
import time

_logger = logging.getLogger(__name__)

# Intentar importar el SDK de Google Gen AI
try:
    from google import genai
    from google.genai import types
    GENAI_AVAILABLE = True
except ImportError:
    GENAI_AVAILABLE = False
    _logger.warning("google-genai package not installed. Install with: pip install google-genai")


class McpChatGeminiService(models.AbstractModel):
    """
    Servicio para integracion con Google Gemini API.
    Maneja la comunicacion con el modelo de IA.
    """
    _name = 'mcp.chat.gemini.service'
    _description = 'Gemini API Service'

    # Modelo por defecto a usar
    DEFAULT_MODEL = 'gemini-2.0-flash'

    def _get_api_key(self):
        """
        Obtiene la API key de Gemini desde las variables de entorno
        o desde la configuracion del sistema.
        """
        # Primero buscar en variables de entorno
        api_key = os.environ.get('GEMINI_API_KEY')

        if not api_key:
            # Buscar en parametros del sistema de Odoo
            api_key = self.env['ir.config_parameter'].sudo().get_param('mcp_chat.gemini_api_key')

        if not api_key:
            raise UserError(
                "No se encontro la API key de Gemini. "
                "Configure la variable de entorno GEMINI_API_KEY o el parametro del sistema mcp_chat.gemini_api_key"
            )

        return api_key

    def _get_client(self):
        """
        Crea y retorna un cliente de Gemini.
        """
        if not GENAI_AVAILABLE:
            raise UserError(
                "El paquete google-genai no esta instalado. "
                "Ejecute: pip install google-genai"
            )

        api_key = self._get_api_key()
        client = genai.Client(api_key=api_key)
        return client

    def _build_contents(self, messages, system_prompt=None):
        """
        Construye el contenido para enviar a Gemini.
        Convierte el historial de mensajes al formato esperado por la API.
        """
        contents = []

        for msg in messages:
            role = 'user' if msg['role'] == 'user' else 'model'
            contents.append(
                types.Content(
                    role=role,
                    parts=[types.Part.from_text(text=msg['content'])]
                )
            )

        return contents

    @api.model
    def generate_response(self, messages, system_prompt=None, model=None):
        """
        Genera una respuesta usando Gemini API.

        Args:
            messages: Lista de mensajes en formato [{'role': 'user/assistant', 'content': '...'}]
            system_prompt: Prompt del sistema (opcional)
            model: Modelo a usar (opcional, usa DEFAULT_MODEL si no se especifica)

        Returns:
            str: Contenido de la respuesta generada
        """
        if not messages:
            raise UserError("Se requiere al menos un mensaje para generar respuesta")

        model_name = model or self.DEFAULT_MODEL

        try:
            client = self._get_client()
            start_time = time.time()

            # Construir contenido
            contents = self._build_contents(messages, system_prompt)

            # Configuracion de generacion
            config = None
            if system_prompt:
                config = types.GenerateContentConfig(
                    system_instruction=system_prompt,
                    temperature=0.7,
                    max_output_tokens=2048,
                )

            # Generar respuesta
            response = client.models.generate_content(
                model=model_name,
                contents=contents,
                config=config,
            )

            processing_time = time.time() - start_time
            _logger.info(f"Gemini response generated in {processing_time:.2f}s using model {model_name}")

            # Extraer texto de la respuesta
            if response.text:
                return response.text
            else:
                _logger.warning("Gemini returned empty response")
                return "No pude generar una respuesta. Por favor, intenta reformular tu pregunta."

        except Exception as e:
            _logger.exception(f"Error calling Gemini API: {str(e)}")
            raise UserError(f"Error al comunicarse con Gemini: {str(e)}")

    @api.model
    def test_connection(self):
        """
        Prueba la conexion con Gemini API.
        Retorna True si la conexion es exitosa.
        """
        try:
            client = self._get_client()
            response = client.models.generate_content(
                model=self.DEFAULT_MODEL,
                contents='Responde solo con: OK'
            )
            return bool(response.text)
        except Exception as e:
            _logger.exception(f"Error testing Gemini connection: {str(e)}")
            return False

    @api.model
    def get_available_models(self):
        """
        Retorna una lista de modelos disponibles.
        """
        return [
            {'id': 'gemini-2.0-flash', 'name': 'Gemini 2.0 Flash', 'description': 'Rapido y eficiente'},
            {'id': 'gemini-2.5-flash', 'name': 'Gemini 2.5 Flash', 'description': 'Ultima version Flash'},
            {'id': 'gemini-2.5-pro', 'name': 'Gemini 2.5 Pro', 'description': 'Mejor calidad'},
        ]
