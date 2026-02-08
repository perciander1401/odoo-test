# -*- coding: utf-8 -*-
from odoo import models, api
from odoo.exceptions import UserError
import logging
import os
import time
import json
import base64
import httpx

_logger = logging.getLogger(__name__)

try:
    from openai import OpenAI
    OPENAI_AVAILABLE = True
except ImportError:
    OPENAI_AVAILABLE = False
    _logger.warning("openai package not installed")


class McpChatDeepSeekService(models.AbstractModel):
    """
    Servicio para integracion con DeepSeek API usando MCP Server.
    DeepSeek API es compatible con OpenAI API, usa el SDK de OpenAI.
    Modelos disponibles: deepseek-reasoner (R1), deepseek-chat (V3.2)
    """
    _name = 'mcp.chat.deepseek.service'
    _description = 'DeepSeek API Service with MCP'

    # Using DeepSeek V3.2 (Chat) - Latest chat model
    DEFAULT_MODEL = 'deepseek-chat'
    DEEPSEEK_BASE_URL = 'https://api.deepseek.com'

    # Unsupported JSON Schema properties (similar to Gemini)
    UNSUPPORTED_SCHEMA_KEYS = {
        'additionalProperties', 'title', 'default', '$schema',
        'definitions', '$defs', '$ref', 'examples', 'format',
        'minLength', 'maxLength', 'minimum', 'maximum', 'pattern',
        'minItems', 'maxItems', 'uniqueItems'
    }

    def _get_api_key(self):
        api_key = os.environ.get('DEEPSEEK_API_KEY')
        if not api_key:
            api_key = self.env['ir.config_parameter'].sudo().get_param('mcp_chat.deepseek_api_key')
        if not api_key:
            raise UserError("No se encontro DEEPSEEK_API_KEY")
        return api_key

    def _get_mcp_server_url(self):
        return os.environ.get('MCP_SERVER_URL', 'http://mcp-proxy:8000/mcp/')

    def _get_client(self):
        if not OPENAI_AVAILABLE:
            raise UserError("openai SDK no instalado")
        return OpenAI(
            api_key=self._get_api_key(),
            base_url=self.DEEPSEEK_BASE_URL
        )

    def _mcp_request(self, method, params=None, session_id=None):
        """Makes HTTP request to MCP server."""
        mcp_url = self._get_mcp_server_url().rstrip('/')
        headers = {
            'Content-Type': 'application/json',
            'Accept': 'application/json, text/event-stream'
        }
        if session_id:
            headers['mcp-session-id'] = session_id

        payload = {
            'jsonrpc': '2.0',
            'method': method,
            'params': params or {},
            'id': int(time.time() * 1000)
        }

        with httpx.Client(timeout=30.0) as client:
            response = client.post(mcp_url, json=payload, headers=headers)
            new_session_id = response.headers.get('mcp-session-id', session_id)

            text = response.text
            if text.startswith('event:'):
                for line in text.split('\n'):
                    if line.startswith('data:'):
                        data = json.loads(line[5:].strip())
                        if 'result' in data:
                            return data['result'], new_session_id
                        elif 'error' in data:
                            raise Exception(data['error'].get('message', str(data['error'])))
            else:
                data = json.loads(text)
                if 'result' in data:
                    return data['result'], new_session_id
                elif 'error' in data:
                    raise Exception(data['error'].get('message', str(data['error'])))

            return None, new_session_id

    def _call_mcp_tool(self, tool_name, args, session_id=None):
        """Calls an MCP tool with an optional existing session."""
        _logger.info(f"[MCP Chat DeepSeek] Calling MCP: {tool_name} with {args}")

        if not session_id:
            _, session_id = self._mcp_request('initialize', {
                'protocolVersion': '2024-11-05',
                'capabilities': {},
                'clientInfo': {'name': 'odoo-mcp-chat-deepseek', 'version': '1.0'}
            })

        result, new_session_id = self._mcp_request('tools/call', {
            'name': tool_name,
            'arguments': args
        }, session_id)

        if result and 'content' in result:
            content_parts = []
            for content in result['content']:
                if content.get('type') == 'text':
                    content_parts.append(content.get('text', ''))
            return "\n".join(content_parts), new_session_id

        return json.dumps(result) if result else "{}", new_session_id

    def _fetch_mcp_tools(self):
        """Fetches tool definitions from MCP server."""
        _logger.info("[MCP Chat DeepSeek] Fetching tools from MCP server...")

        _, session_id = self._mcp_request('initialize', {
            'protocolVersion': '2024-11-05',
            'capabilities': {},
            'clientInfo': {'name': 'odoo-mcp-chat-deepseek', 'version': '1.0'}
        })

        result, _ = self._mcp_request('tools/list', {}, session_id)
        tools = result.get('tools', []) if result else []
        _logger.info(f"[MCP Chat DeepSeek] Found {len(tools)} MCP tools")
        return tools

    def _is_problematic_for_strict_mode(self, prop_def):
        """Check if a property type needs JSON string conversion for strict mode."""
        if not isinstance(prop_def, dict):
            return False

        prop_type = prop_def.get('type')

        # Direct object without properties
        if prop_type == 'object':
            props = prop_def.get('properties', {})
            if not props:
                return True

        # Array types need careful handling
        if prop_type == 'array':
            items = prop_def.get('items', {})
            if not items:
                return True
            if isinstance(items, dict):
                items_type = items.get('type')
                if items_type == 'object' and not items.get('properties'):
                    return True
                if items_type == 'array':
                    return True

        return False

    def _clean_schema_property(self, prop_def, depth=0):
        """Recursively clean a schema property to remove unsupported keys."""
        if not isinstance(prop_def, dict):
            return prop_def

        if depth > 10:
            return {"type": "string"}

        # Handle anyOf/oneOf by extracting first non-null type
        if 'anyOf' in prop_def or 'oneOf' in prop_def:
            union = prop_def.get('anyOf') or prop_def.get('oneOf')
            for opt in union:
                if isinstance(opt, dict) and opt.get('type') != 'null':
                    return self._clean_schema_property(opt, depth + 1)
            return {"type": "string"}

        cleaned = {}

        for key, value in prop_def.items():
            if key in self.UNSUPPORTED_SCHEMA_KEYS:
                continue

            if key == 'properties' and isinstance(value, dict):
                cleaned[key] = {
                    k: self._clean_schema_property(v, depth + 1)
                    for k, v in value.items()
                }
            elif key == 'items' and isinstance(value, dict):
                cleaned[key] = self._clean_schema_property(value, depth + 1)
            else:
                cleaned[key] = value

        return cleaned

    def _transform_tool_for_openai(self, tool):
        """Transform an MCP tool schema to OpenAI function format."""
        tool_name = tool.get('name', '')
        description = tool.get('description', '')
        input_schema = tool.get('inputSchema', {})

        properties = input_schema.get('properties', {})
        required = input_schema.get('required', [])

        transformed_properties = {}
        transformed_required = []
        json_converted_props = []

        for prop_name, prop_def in properties.items():
            cleaned_def = self._clean_schema_property(prop_def)

            if self._is_problematic_for_strict_mode(cleaned_def):
                # Convert to JSON string parameter
                json_prop_name = f"{prop_name}_json"
                original_desc = cleaned_def.get('description', f'{prop_name} data')
                prop_type = cleaned_def.get('type', 'object')

                if prop_type == 'array':
                    example = '[["field", "=", "value"]]'
                    type_hint = "JSON array string"
                else:
                    example = '{"field": "value"}'
                    type_hint = "JSON object string"

                transformed_properties[json_prop_name] = {
                    "type": "string",
                    "description": f"{type_hint} for {prop_name}. {original_desc}. Example: '{example}'"
                }
                json_converted_props.append(prop_name)
                _logger.debug(f"[MCP Chat DeepSeek] Converted {prop_name} to JSON string")

                if prop_name in required:
                    transformed_required.append(json_prop_name)
            else:
                transformed_properties[prop_name] = cleaned_def
                if prop_name in required:
                    transformed_required.append(prop_name)

        function_def = {
            "type": "function",
            "function": {
                "name": tool_name,
                "description": description,
                "parameters": {
                    "type": "object",
                    "properties": transformed_properties,
                    "required": transformed_required if transformed_required else []
                }
            }
        }

        return function_def, json_converted_props

    def _get_introspection_tool(self):
        """Returns a local introspection tool definition."""
        return {
            "type": "function",
            "function": {
                "name": "get_model_fields",
                "description": "Get the fields/schema of an Odoo model. Use this BEFORE creating or updating records.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "model": {
                            "type": "string",
                            "description": "The Odoo model name (e.g., 'product.template', 'res.partner')"
                        }
                    },
                    "required": ["model"]
                }
            }
        }

    def _get_all_tools(self):
        """Gets all tools: MCP tools (transformed) + local introspection tools."""
        mcp_tools = self._fetch_mcp_tools()

        tool_declarations = []
        json_conversions = {}

        for tool in mcp_tools:
            try:
                transformed, converted_props = self._transform_tool_for_openai(tool)
                tool_declarations.append(transformed)
                if converted_props:
                    json_conversions[tool['name']] = converted_props
                    _logger.info(f"[MCP Chat DeepSeek] Tool '{tool['name']}' - JSON conversions: {converted_props}")
            except Exception as e:
                _logger.warning(f"[MCP Chat DeepSeek] Failed to transform tool {tool.get('name', 'unknown')}: {e}")

        # Add local introspection tool
        tool_declarations.append(self._get_introspection_tool())

        _logger.info(f"[MCP Chat DeepSeek] Prepared {len(tool_declarations)} tools")
        return tool_declarations, json_conversions

    def _execute_introspection_tool(self, tool_name, args):
        """Execute local introspection tools."""
        if tool_name == "get_model_fields":
            model_name = args.get('model', '')
            try:
                result, _ = self._call_mcp_tool('search_records', {
                    'model': 'ir.model.fields',
                    'domain': [['model', '=', model_name]],
                    'fields': ['name', 'field_description', 'ttype', 'required'],
                    'limit': 100
                })
                return result
            except Exception as e:
                _logger.warning(f"[MCP Chat DeepSeek] Could not fetch model fields: {e}")
                return json.dumps({"error": f"Could not fetch fields for model {model_name}"})

        return json.dumps({"error": f"Unknown introspection tool: {tool_name}"})

    def _execute_tool(self, tool_name, args, json_conversions, mcp_session_id=None):
        """Execute a tool, handling JSON string conversions."""
        _logger.info(f"[MCP Chat DeepSeek] Executing tool: {tool_name} with args: {args}")

        if tool_name == "get_model_fields":
            result = self._execute_introspection_tool(tool_name, args)
            return result, mcp_session_id

        # Convert JSON string parameters back to objects
        converted_args = dict(args)
        converted_props = json_conversions.get(tool_name, [])

        for prop_name in converted_props:
            json_prop_name = f"{prop_name}_json"
            if json_prop_name in converted_args:
                json_value = converted_args[json_prop_name]
                try:
                    converted_args[prop_name] = json.loads(json_value)
                    del converted_args[json_prop_name]
                    _logger.debug(f"[MCP Chat DeepSeek] Converted {json_prop_name} to {prop_name}")
                except json.JSONDecodeError as e:
                    _logger.error(f"[MCP Chat DeepSeek] Failed to parse JSON for {json_prop_name}: {e}")
                    return json.dumps({"error": f"Invalid JSON in {json_prop_name}: {e}"}), mcp_session_id

        # Call MCP tool
        result, new_session_id = self._call_mcp_tool(tool_name, converted_args, mcp_session_id)
        return result, new_session_id

    def _format_tool_log(self, tool_call_log):
        """Format tool call log for display in UI."""
        if not tool_call_log:
            return ""

        lines = ["\n\n---\n**Acciones ejecutadas:**"]
        for i, call in enumerate(tool_call_log, 1):
            status = "✓" if call['success'] else "✗"
            args_str = ", ".join(f"{k}={v}" for k, v in call['args'].items())
            lines.append(f"{i}. {status} `{call['name']}({args_str})`")
            if call.get('result_preview') and not call['success']:
                lines.append(f"   → Error: {call['result_preview']}")

        return "\n".join(lines)

    @api.model
    def generate_response(self, messages, system_prompt=None, model=None, attachments=None):
        """
        Generate response using DeepSeek with MCP tools.

        Args:
            messages: List of message dicts with 'role' and 'content'
            system_prompt: Optional system instruction
            model: Optional model name override
            attachments: Not supported yet (DeepSeek API limitation)
        """
        if not messages:
            raise UserError("Se requiere al menos un mensaje")

        model_name = model or self.DEFAULT_MODEL
        _logger.info(f"[MCP Chat DeepSeek] Using model: {model_name}")

        if attachments:
            _logger.warning("[MCP Chat DeepSeek] Attachments not yet supported with DeepSeek API")

        try:
            client = self._get_client()

            # Build messages in OpenAI format
            openai_messages = []
            if system_prompt:
                openai_messages.append({"role": "system", "content": system_prompt})

            for msg in messages:
                openai_messages.append({
                    "role": "user" if msg['role'] == 'user' else "assistant",
                    "content": msg['content']
                })

            # Get all tools
            tool_declarations, json_conversions = self._get_all_tools()
            _logger.info(f"[MCP Chat DeepSeek] Loaded {len(tool_declarations)} tools")

            # DeepSeek supports up to 128 tool calls
            max_tool_calls = 100
            tool_call_log = []
            tool_call_count = 0
            mcp_session_id = None

            _logger.info("[MCP Chat DeepSeek] Sending to DeepSeek...")
            response = client.chat.completions.create(
                model=model_name,
                messages=openai_messages,
                tools=tool_declarations,
                tool_choice="auto"
            )

            # Handle tool calls
            while tool_call_count < max_tool_calls:
                message = response.choices[0].message

                # Check if there are tool calls
                if not message.tool_calls:
                    break

                # Process each tool call
                openai_messages.append(message)

                for tool_call in message.tool_calls:
                    tool_call_count += 1
                    _logger.info(f"[MCP Chat DeepSeek] Tool call {tool_call_count}: {tool_call.function.name}")

                    # Parse arguments
                    try:
                        tool_args = json.loads(tool_call.function.arguments)
                    except json.JSONDecodeError:
                        tool_args = {}

                    # Execute tool
                    tool_result, mcp_session_id = self._execute_tool(
                        tool_call.function.name,
                        tool_args,
                        json_conversions,
                        mcp_session_id
                    )

                    _logger.info(f"[MCP Chat DeepSeek] Tool result: {str(tool_result)[:200]}...")

                    # Track tool call for UI display
                    result_preview = str(tool_result)[:100]
                    if len(str(tool_result)) > 100:
                        result_preview += "..."
                    is_error = "error" in result_preview.lower() or "Error" in str(tool_result)[:200]
                    tool_call_log.append({
                        'name': tool_call.function.name,
                        'args': {k: (v[:50] + '...' if isinstance(v, str) and len(v) > 50 else v) for k, v in tool_args.items()},
                        'success': not is_error,
                        'result_preview': result_preview if is_error else None
                    })

                    # Add tool response to messages
                    openai_messages.append({
                        "role": "tool",
                        "tool_call_id": tool_call.id,
                        "content": tool_result
                    })

                # Continue conversation
                response = client.chat.completions.create(
                    model=model_name,
                    messages=openai_messages,
                    tools=tool_declarations,
                    tool_choice="auto"
                )

            _logger.info(f"[MCP Chat DeepSeek] Completed with {tool_call_count} tool calls")

            # Extract final response
            final_message = response.choices[0].message

            if final_message.content:
                final_text = final_message.content
                if tool_call_log:
                    final_text += self._format_tool_log(tool_call_log)
                return final_text

            # If no content but tool calls were executed
            if tool_call_count > 0:
                return f"[LOG] Tarea completada. Se ejecutaron {tool_call_count} acciones." + self._format_tool_log(tool_call_log)

            return "[LOG] No pude generar una respuesta." + self._format_tool_log(tool_call_log)

        except Exception as e:
            _logger.exception(f"[MCP Chat DeepSeek] Error: {str(e)}")
            raise UserError(f"Error en DeepSeek API: {str(e)}")

    @api.model
    def test_connection(self):
        try:
            client = self._get_client()
            response = client.chat.completions.create(
                model=self.DEFAULT_MODEL,
                messages=[{"role": "user", "content": "Responde solo: OK"}]
            )
            return bool(response.choices[0].message.content)
        except Exception as e:
            _logger.exception(f"[MCP Chat DeepSeek] Test error: {str(e)}")
            return False

    @api.model
    def test_mcp_connection(self):
        try:
            result, _ = self._call_mcp_tool('search_records', {
                'model': 'product.template',
                'limit': 1
            })
            return bool(result)
        except Exception as e:
            _logger.exception(f"[MCP Chat DeepSeek] MCP test error: {str(e)}")
            return False

    @api.model
    def get_available_models(self):
        return [
            {'id': 'deepseek-reasoner', 'name': 'DeepSeek R1 (Reasoner)', 'description': 'Advanced reasoning model (default)'},
            {'id': 'deepseek-chat', 'name': 'DeepSeek V3.2 (Chat)', 'description': 'Latest chat model'},
        ]
