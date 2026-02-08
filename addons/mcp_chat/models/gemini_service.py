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
    from google import genai
    from google.genai import types
    GENAI_AVAILABLE = True
except ImportError:
    GENAI_AVAILABLE = False
    _logger.warning("google-genai package not installed")


class McpChatGeminiService(models.AbstractModel):
    """
    Servicio para integracion con Google Gemini API usando MCP Server.
    Dynamically fetches tools from MCP and transforms schemas for Gemini compatibility.
    Uses JSON String pattern for generic object parameters.
    """
    _name = 'mcp.chat.gemini.service'
    _description = 'Gemini API Service with MCP'

    # Gemini 3 Flash Preview - multimodal support (images, audio, video)
    DEFAULT_MODEL = 'gemini-3-flash-preview'

    # Unsupported JSON Schema properties in Gemini
    UNSUPPORTED_SCHEMA_KEYS = {
        'additionalProperties', 'title', 'default', '$schema',
        'definitions', '$defs', '$ref', 'examples', 'format',
        'minLength', 'maxLength', 'minimum', 'maximum', 'pattern',
        'minItems', 'maxItems', 'uniqueItems'
    }

    def _get_api_key(self):
        api_key = os.environ.get('GEMINI_API_KEY')
        if not api_key:
            api_key = self.env['ir.config_parameter'].sudo().get_param('mcp_chat.gemini_api_key')
        if not api_key:
            raise UserError("No se encontro GEMINI_API_KEY")
        return api_key

    def _get_mcp_server_url(self):
        return os.environ.get('MCP_SERVER_URL', 'http://mcp-proxy:8000/mcp/')

    def _get_client(self):
        if not GENAI_AVAILABLE:
            raise UserError("google-genai no instalado")
        return genai.Client(api_key=self._get_api_key())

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
        _logger.info(f"[MCP Chat] Calling MCP: {tool_name} with {args}")

        if not session_id:
            _, session_id = self._mcp_request('initialize', {
                'protocolVersion': '2024-11-05',
                'capabilities': {},
                'clientInfo': {'name': 'odoo-mcp-chat', 'version': '1.0'}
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
        _logger.info("[MCP Chat] Fetching tools from MCP server...")

        _, session_id = self._mcp_request('initialize', {
            'protocolVersion': '2024-11-05',
            'capabilities': {},
            'clientInfo': {'name': 'odoo-mcp-chat', 'version': '1.0'}
        })

        result, _ = self._mcp_request('tools/list', {}, session_id)
        tools = result.get('tools', []) if result else []
        _logger.info(f"[MCP Chat] Found {len(tools)} MCP tools")
        return tools

    def _is_problematic_for_gemini3(self, prop_def):
        """
        Check if a property type is problematic for Gemini 3's strict validation.
        These types need to be converted to JSON strings.

        Problematic types:
        - Generic object without defined properties
        - Arrays with generic object items
        - Arrays of arrays (like Odoo domain filters)
        - Any complex nested structures
        """
        if not isinstance(prop_def, dict):
            return False

        prop_type = prop_def.get('type')

        # Direct object without properties - PROBLEMATIC
        if prop_type == 'object':
            props = prop_def.get('properties', {})
            if not props:
                return True

        # Array types need careful handling
        if prop_type == 'array':
            items = prop_def.get('items', {})
            if not items:
                # Array without items definition - PROBLEMATIC
                return True
            if isinstance(items, dict):
                items_type = items.get('type')
                # Array of objects without properties - PROBLEMATIC
                if items_type == 'object' and not items.get('properties'):
                    return True
                # Array of arrays (like domain filters) - PROBLEMATIC
                if items_type == 'array':
                    return True

        return False

    def _clean_schema_property(self, prop_def, depth=0):
        """
        Recursively clean a schema property to remove Gemini-unsupported keys.
        Also handles anyOf/oneOf unions.
        For Gemini 3, this needs to be more aggressive.
        """
        if not isinstance(prop_def, dict):
            return prop_def

        if depth > 10:  # Prevent infinite recursion
            return {"type": "string"}

        # Handle anyOf/oneOf by extracting first non-null type
        if 'anyOf' in prop_def or 'oneOf' in prop_def:
            union = prop_def.get('anyOf') or prop_def.get('oneOf')
            for opt in union:
                if isinstance(opt, dict) and opt.get('type') != 'null':
                    return self._clean_schema_property(opt, depth + 1)
            # If all are null or invalid, return string type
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

    def _transform_tool_for_gemini(self, tool):
        """
        Transform an MCP tool schema to be compatible with Gemini 3's strict validation.
        Converts problematic types (generic objects, complex arrays) to JSON strings.
        Returns the transformed tool definition and a list of converted properties.
        """
        tool_name = tool.get('name', '')
        description = tool.get('description', '')
        input_schema = tool.get('inputSchema', {})

        properties = input_schema.get('properties', {})
        required = input_schema.get('required', [])

        transformed_properties = {}
        transformed_required = []
        json_converted_props = []  # Track which props were converted to JSON strings

        for prop_name, prop_def in properties.items():
            # First clean the property of unsupported keys
            cleaned_def = self._clean_schema_property(prop_def)

            # Check if this type is problematic for Gemini 3's strict validation
            if self._is_problematic_for_gemini3(cleaned_def):
                # Convert to JSON string parameter
                json_prop_name = f"{prop_name}_json"
                original_desc = cleaned_def.get('description', f'{prop_name} data')
                prop_type = cleaned_def.get('type', 'object')

                # Create helpful description based on the original type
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
                _logger.debug(f"[MCP Chat] Converted {prop_name} ({prop_type}) to JSON string for Gemini 3 compatibility")

                if prop_name in required:
                    transformed_required.append(json_prop_name)
            else:
                # Use the cleaned property as-is
                transformed_properties[prop_name] = cleaned_def
                if prop_name in required:
                    transformed_required.append(prop_name)

        transformed_tool = {
            "name": tool_name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": transformed_properties,
            }
        }

        if transformed_required:
            transformed_tool["parameters"]["required"] = transformed_required

        return transformed_tool, json_converted_props

    def _get_introspection_tool(self):
        """
        Returns a local introspection tool definition.
        This helps the model know what fields are available for a model.
        """
        return {
            "name": "get_model_fields",
            "description": "Get the fields/schema of an Odoo model. Use this BEFORE creating or updating records to know what fields are available and their types. Essential for knowing field names like 'list_price' vs 'price', 'partner_id' vs 'customer_id', etc.",
            "parameters": {
                "type": "object",
                "properties": {
                    "model": {
                        "type": "string",
                        "description": "The Odoo model name (e.g., 'product.template', 'res.partner', 'sale.order')"
                    }
                },
                "required": ["model"]
            }
        }

    def _get_all_tools(self):
        """
        Gets all tools: MCP tools (transformed) + local introspection tools.
        Returns tuple of (tool_declarations, json_conversions_map).
        """
        # Fetch and transform MCP tools
        mcp_tools = self._fetch_mcp_tools()

        tool_declarations = []
        json_conversions = {}  # tool_name -> list of converted prop names

        for tool in mcp_tools:
            try:
                transformed, converted_props = self._transform_tool_for_gemini(tool)
                tool_declarations.append(transformed)
                if converted_props:
                    json_conversions[tool['name']] = converted_props
                    _logger.info(f"[MCP Chat] Tool '{tool['name']}' - JSON string conversions: {converted_props}")
                else:
                    _logger.debug(f"[MCP Chat] Tool '{tool['name']}' - no conversions needed")
            except Exception as e:
                _logger.warning(f"[MCP Chat] Failed to transform tool {tool.get('name', 'unknown')}: {e}")

        # Add local introspection tool
        tool_declarations.append(self._get_introspection_tool())

        _logger.info(f"[MCP Chat] Prepared {len(tool_declarations)} tools for Gemini")
        return tool_declarations, json_conversions

    def _execute_introspection_tool(self, tool_name, args):
        """Execute local introspection tools."""
        if tool_name == "get_model_fields":
            model_name = args.get('model', '')
            # Use MCP's search to get field info, or call Odoo directly
            try:
                # Try to get model fields via Odoo's ir.model.fields
                result, _ = self._call_mcp_tool('search_records', {
                    'model': 'ir.model.fields',
                    'domain': [['model', '=', model_name]],
                    'fields': ['name', 'field_description', 'ttype', 'required'],
                    'limit': 100
                })
                return result
            except Exception as e:
                _logger.warning(f"[MCP Chat] Could not fetch model fields: {e}")
                return json.dumps({"error": f"Could not fetch fields for model {model_name}"})

        return json.dumps({"error": f"Unknown introspection tool: {tool_name}"})

    def _execute_tool(self, tool_name, args, json_conversions, mcp_session_id=None):
        """
        Execute a tool, handling JSON string conversions and routing.
        Returns (result, new_session_id).
        """
        _logger.info(f"[MCP Chat] Executing tool: {tool_name} with args: {args}")

        # Check if this is a local introspection tool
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
                    _logger.debug(f"[MCP Chat] Converted {json_prop_name} to {prop_name}: {converted_args[prop_name]}")
                except json.JSONDecodeError as e:
                    _logger.error(f"[MCP Chat] Failed to parse JSON for {json_prop_name}: {e}")
                    return json.dumps({"error": f"Invalid JSON in {json_prop_name}: {e}"}), mcp_session_id

        # Call MCP tool
        result, new_session_id = self._call_mcp_tool(tool_name, converted_args, mcp_session_id)
        return result, new_session_id

    # Supported MIME types for Gemini multimodal
    SUPPORTED_IMAGE_TYPES = {
        'image/jpeg', 'image/png', 'image/gif', 'image/webp',
        'image/heic', 'image/heif'
    }
    SUPPORTED_DOCUMENT_TYPES = {
        'application/pdf',
        'text/plain', 'text/html', 'text/css', 'text/javascript',
        'text/x-python', 'application/x-python-code',
        'text/markdown', 'text/csv',
        'application/json', 'application/xml',
    }
    SUPPORTED_AUDIO_TYPES = {
        'audio/wav', 'audio/mp3', 'audio/mpeg', 'audio/aiff',
        'audio/aac', 'audio/ogg', 'audio/flac', 'audio/webm',
        'audio/mp4'
    }
    SUPPORTED_VIDEO_TYPES = {
        'video/mp4', 'video/mpeg', 'video/mov', 'video/avi',
        'video/x-flv', 'video/mpg', 'video/webm', 'video/wmv', 'video/3gpp'
    }

    def _get_supported_mime_type(self, mimetype):
        """
        Check if mimetype is supported and normalize it.
        Returns normalized mimetype or None if not supported.
        """
        if not mimetype:
            return None

        mimetype = mimetype.lower().split(';')[0].strip()

        # Check all supported types
        all_supported = (
            self.SUPPORTED_IMAGE_TYPES |
            self.SUPPORTED_DOCUMENT_TYPES |
            self.SUPPORTED_AUDIO_TYPES |
            self.SUPPORTED_VIDEO_TYPES
        )

        if mimetype in all_supported:
            return mimetype

        # Handle common aliases
        aliases = {
            'application/octet-stream': None,  # Need to determine from extension
            'image/jpg': 'image/jpeg',
        }

        return aliases.get(mimetype)

    def _create_attachment_part(self, attachment_data):
        """
        Create a Gemini Part from attachment data.

        Args:
            attachment_data: dict with 'name', 'mimetype', 'datas' (base64), 'file_size'

        Returns:
            types.Part or None if attachment is not supported
        """
        name = attachment_data.get('name', 'file')
        mimetype = attachment_data.get('mimetype', '')
        datas_b64 = attachment_data.get('datas')
        file_size = attachment_data.get('file_size', 0)

        _logger.info(f"[MCP Chat] Processing attachment: {name}, mimetype={mimetype}, size={file_size}, has_data={bool(datas_b64)}")

        if not datas_b64:
            _logger.warning(f"[MCP Chat] Attachment {name} has no data")
            return None

        # Check file size (20MB limit for inline data)
        max_size = 20 * 1024 * 1024  # 20MB
        if file_size > max_size:
            _logger.warning(f"[MCP Chat] Attachment {name} exceeds 20MB limit ({file_size} bytes)")
            return None

        # Normalize and validate mimetype
        normalized_mime = self._get_supported_mime_type(mimetype)

        # Try to infer from extension if mime type not recognized
        if not normalized_mime:
            ext = name.lower().split('.')[-1] if '.' in name else ''
            ext_to_mime = {
                'jpg': 'image/jpeg', 'jpeg': 'image/jpeg',
                'png': 'image/png', 'gif': 'image/gif',
                'webp': 'image/webp', 'heic': 'image/heic',
                'pdf': 'application/pdf',
                'txt': 'text/plain', 'py': 'text/x-python',
                'js': 'text/javascript', 'json': 'application/json',
                'html': 'text/html', 'css': 'text/css',
                'md': 'text/markdown', 'csv': 'text/csv',
                'xml': 'application/xml',
                'mp3': 'audio/mp3', 'wav': 'audio/wav',
                'mp4': 'video/mp4', 'webm': 'video/webm',
            }
            normalized_mime = ext_to_mime.get(ext)
            if normalized_mime:
                _logger.info(f"[MCP Chat] Inferred mime type from extension: {ext} -> {normalized_mime}")

        if not normalized_mime:
            _logger.warning(f"[MCP Chat] Unsupported file type: {mimetype} for {name}")
            return None

        try:
            # Handle both bytes and string base64 data (Odoo can return either)
            if isinstance(datas_b64, bytes):
                datas_b64 = datas_b64.decode('utf-8')

            # Decode base64 data
            file_bytes = base64.b64decode(datas_b64)

            _logger.info(f"[MCP Chat] Creating attachment part: {name} ({normalized_mime}, {len(file_bytes)} bytes)")

            # Create Part from bytes
            return types.Part.from_bytes(
                data=file_bytes,
                mime_type=normalized_mime
            )
        except Exception as e:
            _logger.exception(f"[MCP Chat] Error creating attachment part for {name}: {e}")
            return None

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

    def _build_contents(self, messages, attachments=None):
        """
        Build Gemini content from messages.

        Args:
            messages: List of message dicts with 'role' and 'content'
            attachments: Optional list of attachment data dicts for the last user message
        """
        contents = []

        for i, msg in enumerate(messages):
            role = 'user' if msg['role'] == 'user' else 'model'
            parts = [types.Part.from_text(text=msg['content'])]

            # Add attachments to the last user message
            is_last_message = (i == len(messages) - 1)
            is_user_message = (msg['role'] == 'user')

            if is_last_message and is_user_message and attachments:
                for att_data in attachments:
                    att_part = self._create_attachment_part(att_data)
                    if att_part:
                        # Insert attachment before text (recommended by Gemini docs)
                        parts.insert(0, att_part)

            contents.append(
                types.Content(
                    role=role,
                    parts=parts
                )
            )

        return contents

    @api.model
    def generate_response(self, messages, system_prompt=None, model=None, attachments=None):
        """
        Generate response using Gemini with dynamically loaded MCP tools.

        Args:
            messages: List of message dicts with 'role' and 'content'
            system_prompt: Optional system instruction for the model
            model: Optional model name override
            attachments: Optional list of attachment data dicts for the current message
                         Each dict should have: name, mimetype, datas (base64), file_size
        """
        if not messages:
            raise UserError("Se requiere al menos un mensaje")

        model_name = model or self.DEFAULT_MODEL
        _logger.info(f"[MCP Chat] Using model: {model_name}")

        if attachments:
            _logger.info(f"[MCP Chat] Processing {len(attachments)} attachments")

        try:
            client = self._get_client()
            contents = self._build_contents(messages, attachments=attachments)

            # Get all tools (MCP + introspection)
            tool_declarations, json_conversions = self._get_all_tools()
            _logger.info(f"[MCP Chat] Loaded {len(tool_declarations)} tools, {len(json_conversions)} with JSON conversions")

            tools = types.Tool(function_declarations=tool_declarations)

            # Gemini 3 recommends temperature=1.0 (default)
            # Lower values may cause unexpected looping behavior
            config = types.GenerateContentConfig(
                tools=[tools],
                temperature=1.0,
                max_output_tokens=8192,
            )
            if system_prompt:
                config = types.GenerateContentConfig(
                    system_instruction=system_prompt,
                    tools=[tools],
                    temperature=1.0,
                    max_output_tokens=8192,
                )

            # Generate response
            _logger.info("[MCP Chat] Sending to Gemini...")
            response = client.models.generate_content(
                model=model_name,
                contents=contents,
                config=config,
            )

            # Handle tool calls
            # Complex inventory operations may need many steps (search, create, update per item)
            max_tool_calls = 100
            tool_call_log = []  # Track tool calls for UI display
            tool_call_count = 0
            mcp_session_id = None

            while tool_call_count < max_tool_calls:
                if not response.candidates or not response.candidates[0].content:
                    break
                if not response.candidates[0].content.parts:
                    break

                function_call = None
                for part in response.candidates[0].content.parts:
                    if hasattr(part, 'function_call') and part.function_call:
                        function_call = part.function_call
                        break

                if not function_call:
                    break

                tool_call_count += 1
                _logger.info(f"[MCP Chat] Tool call {tool_call_count}: {function_call.name}")

                # Execute tool with JSON conversion handling
                tool_args = dict(function_call.args) if function_call.args else {}
                tool_result, mcp_session_id = self._execute_tool(
                    function_call.name,
                    tool_args,
                    json_conversions,
                    mcp_session_id
                )

                _logger.info(f"[MCP Chat] Tool result: {str(tool_result)[:200]}...")

                # Track tool call for UI display
                result_preview = str(tool_result)[:100]
                if len(str(tool_result)) > 100:
                    result_preview += "..."
                is_error = "error" in result_preview.lower() or "Error" in str(tool_result)[:200]
                tool_call_log.append({
                    'name': function_call.name,
                    'args': {k: (v[:50] + '...' if isinstance(v, str) and len(v) > 50 else v) for k, v in tool_args.items()},
                    'success': not is_error,
                    'result_preview': result_preview if is_error else None
                })

                # Continue conversation
                function_response_part = types.Part.from_function_response(
                    name=function_call.name,
                    response={"result": tool_result},
                )

                contents.append(response.candidates[0].content)
                contents.append(types.Content(role="user", parts=[function_response_part]))

                response = client.models.generate_content(
                    model=model_name,
                    contents=contents,
                    config=config,
                )

            _logger.info(f"[MCP Chat] Completed with {tool_call_count} tool calls")

            # Log response details for debugging
            _logger.info(f"[MCP Chat] Response candidates: {len(response.candidates) if response.candidates else 0}")
            if response.candidates:
                candidate = response.candidates[0]
                _logger.info(f"[MCP Chat] Candidate finish_reason: {candidate.finish_reason if hasattr(candidate, 'finish_reason') else 'N/A'}")
                if hasattr(candidate, 'safety_ratings') and candidate.safety_ratings:
                    _logger.info(f"[MCP Chat] Safety ratings: {candidate.safety_ratings}")
                # Debug: log all parts in the response with full detail
                if candidate.content and candidate.content.parts:
                    _logger.info(f"[MCP Chat] Response has {len(candidate.content.parts)} parts")
                    for i, part in enumerate(candidate.content.parts):
                        part_type = "unknown"
                        part_details = []

                        # Check all known part attributes
                        if hasattr(part, 'text'):
                            if part.text:
                                part_type = f"text ({len(part.text)} chars)"
                            elif part.text == "":
                                part_type = "text (empty)"
                            part_details.append(f"text={repr(part.text)[:100]}")

                        if hasattr(part, 'thought'):
                            part_details.append(f"thought={part.thought}")
                            if part.thought:
                                part_type = "thought_text"

                        if hasattr(part, 'function_call') and part.function_call:
                            part_type = f"function_call ({part.function_call.name})"
                            part_details.append(f"function_call={part.function_call.name}")

                        if hasattr(part, 'function_response') and part.function_response:
                            part_type = "function_response"
                            part_details.append("has_function_response")

                        if hasattr(part, 'executable_code') and part.executable_code:
                            part_type = "executable_code"
                            part_details.append("has_executable_code")

                        if hasattr(part, 'code_execution_result') and part.code_execution_result:
                            part_type = "code_execution_result"
                            part_details.append("has_code_execution_result")

                        if hasattr(part, 'inline_data') and part.inline_data:
                            part_type = "inline_data"
                            part_details.append("has_inline_data")

                        # Log full part info for debugging
                        _logger.info(f"[MCP Chat] Part {i}: {part_type} - details: {part_details}")

                        # Log all attributes for truly unknown parts
                        if part_type == "unknown":
                            # Try to serialize using model_dump (Pydantic) or to_dict
                            try:
                                if hasattr(part, 'model_dump'):
                                    dumped = part.model_dump()
                                    _logger.warning(f"[MCP Chat] Unknown part model_dump: {json.dumps(dumped, default=str)[:500]}")
                                elif hasattr(part, 'to_dict'):
                                    dumped = part.to_dict()
                                    _logger.warning(f"[MCP Chat] Unknown part to_dict: {json.dumps(dumped, default=str)[:500]}")
                                elif hasattr(part, '__dict__'):
                                    _logger.warning(f"[MCP Chat] Unknown part __dict__: {part.__dict__}")
                            except Exception as dump_err:
                                _logger.warning(f"[MCP Chat] Could not dump part: {dump_err}")

                            attrs = [a for a in dir(part) if not a.startswith('_')]
                            _logger.warning(f"[MCP Chat] Unknown part type! Attributes: {attrs}")
                            for attr in attrs:
                                try:
                                    val = getattr(part, attr)
                                    if val is not None and not callable(val):
                                        _logger.warning(f"[MCP Chat]   {attr} = {repr(val)[:200]}")
                                except Exception:
                                    pass
                else:
                    _logger.warning(f"[MCP Chat] Response has no content or no parts")

            # Extract text response
            try:
                if response.text:
                    return response.text
            except Exception as text_err:
                _logger.warning(f"[MCP Chat] Could not get response.text: {text_err}")

            # Try to extract text from parts manually
            if response.candidates and response.candidates[0].content and response.candidates[0].content.parts:
                text_parts = []
                thought_parts = []

                for part in response.candidates[0].content.parts:
                    # In Gemini 3, 'thought' is a boolean flag on text parts
                    # If thought=True, it's internal reasoning, not final response
                    is_thought = getattr(part, 'thought', False)

                    if hasattr(part, 'text') and part.text is not None:
                        if is_thought:
                            # This is model's internal reasoning - log but don't include
                            _logger.info(f"[MCP Chat] Found thought text: {part.text[:100]}...")
                            thought_parts.append(part.text)
                        elif part.text:  # Non-empty text
                            text_parts.append(part.text)
                        # Empty text with thought=False is ignored

                    # Handle code execution results (Gemini 3 feature)
                    elif hasattr(part, 'code_execution_result') and part.code_execution_result:
                        result = part.code_execution_result
                        if hasattr(result, 'output') and result.output:
                            text_parts.append(f"```\n{result.output}\n```")

                if text_parts:
                    final_text = "\n".join(text_parts)
                    # Append tool call log if there were any
                    if tool_call_log:
                        final_text += self._format_tool_log(tool_call_log)
                    return final_text

                # If we only have thoughts, the model reasoned but didn't give a final answer
                if thought_parts:
                    _logger.warning(f"[MCP Chat] Response only contains thoughts ({len(thought_parts)} parts), no final answer")
                    return "[LOG] He procesado tu solicitud. ¿Hay algo más en lo que pueda ayudarte?" + self._format_tool_log(tool_call_log)

                # Check if there's a pending function call we didn't process
                for part in response.candidates[0].content.parts:
                    if hasattr(part, 'function_call') and part.function_call:
                        _logger.warning(f"[MCP Chat] Response has unprocessed function_call: {part.function_call.name}")
                        return f"[LOG] El modelo quiso ejecutar otra acción ({part.function_call.name}) pero se alcanzó el límite de {max_tool_calls} llamadas." + self._format_tool_log(tool_call_log)

            # Check for blocked response
            if response.candidates:
                candidate = response.candidates[0]
                finish_reason = getattr(candidate, 'finish_reason', None)
                if finish_reason:
                    finish_reason_str = str(finish_reason)
                    if 'SAFETY' in finish_reason_str:
                        _logger.warning(f"[MCP Chat] Response blocked by safety filter: {finish_reason}")
                        return f"[LOG] La respuesta fue bloqueada por filtros de seguridad." + self._format_tool_log(tool_call_log)
                    elif 'RECITATION' in finish_reason_str:
                        _logger.warning(f"[MCP Chat] Response blocked due to recitation: {finish_reason}")
                        return f"[LOG] La respuesta no pudo completarse (recitación)." + self._format_tool_log(tool_call_log)
                    elif finish_reason_str not in ['STOP', 'FinishReason.STOP']:
                        _logger.warning(f"[MCP Chat] Unexpected finish reason: {finish_reason}")
                        return f"[LOG] Error en la generación: {finish_reason_str}" + self._format_tool_log(tool_call_log)

            # If we got here with tool calls executed but no text response,
            # ask Gemini to summarize the results for the user
            if tool_call_count > 0:
                _logger.info(f"[MCP Chat] No text response after {tool_call_count} tool calls - requesting summary")
                try:
                    # Build a fresh simple conversation for the summary request
                    # Include the tool results so the model has context
                    tool_results_summary = []
                    for log_entry in tool_call_log:
                        status = "success" if log_entry['success'] else "error"
                        args_str = ", ".join(f"{k}={v}" for k, v in log_entry['args'].items())
                        tool_results_summary.append(f"- {log_entry['name']}({args_str}): {status}")

                    # Extract the last few tool results from contents for context
                    last_tool_results = []
                    for c in reversed(contents):
                        if c.role == "user" and c.parts:
                            for p in c.parts:
                                if hasattr(p, 'function_response') and p.function_response:
                                    result_data = p.function_response.response
                                    last_tool_results.append(str(result_data)[:500])
                        if len(last_tool_results) >= 3:
                            break

                    summary_prompt = (
                        f"You executed {tool_call_count} actions. Here are the results:\n\n"
                        + "\n".join(reversed(last_tool_results))
                        + "\n\nPlease provide a clear, helpful summary of what you found for the user. "
                        + "Answer in the same language the user used in their original message."
                    )

                    summary_response = client.models.generate_content(
                        model=model_name,
                        contents=[types.Content(
                            role="user",
                            parts=[types.Part.from_text(text=summary_prompt)]
                        )],
                        config=types.GenerateContentConfig(
                            temperature=1.0,
                            max_output_tokens=4096,
                        ),
                    )

                    # Try response.text first
                    summary_text = ""
                    try:
                        if summary_response.text:
                            summary_text = summary_response.text
                    except Exception:
                        pass

                    # Fallback: extract from parts
                    if not summary_text and summary_response.candidates and summary_response.candidates[0].content:
                        for part in summary_response.candidates[0].content.parts:
                            if hasattr(part, 'text') and part.text and not getattr(part, 'thought', False):
                                summary_text += part.text

                    _logger.info(f"[MCP Chat] Summary response: {summary_text[:200] if summary_text else 'EMPTY'}")

                    if summary_text:
                        return summary_text + self._format_tool_log(tool_call_log)
                except Exception as summary_err:
                    _logger.warning(f"[MCP Chat] Failed to get summary: {summary_err}")

                return f"[LOG] Tarea completada. Se ejecutaron {tool_call_count} acciones." + self._format_tool_log(tool_call_log)

            _logger.warning("[MCP Chat] Empty response - no text found in response")
            return "[LOG] No pude generar una respuesta." + self._format_tool_log(tool_call_log)

        except Exception as e:
            _logger.exception(f"[MCP Chat] Error: {str(e)}")
            raise UserError(f"Error en Gemini API: {str(e)}")

    @api.model
    def test_connection(self):
        try:
            client = self._get_client()
            response = client.models.generate_content(
                model=self.DEFAULT_MODEL,
                contents='Responde solo: OK'
            )
            return bool(response.text)
        except Exception as e:
            _logger.exception(f"[MCP Chat] Test error: {str(e)}")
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
            _logger.exception(f"[MCP Chat] MCP test error: {str(e)}")
            return False

    @api.model
    def get_available_models(self):
        return [
            {'id': 'gemini-3-pro-preview', 'name': 'Gemini 3 Pro Preview', 'description': 'Most intelligent multimodal model (current default)'},
            {'id': 'gemini-3-flash-preview', 'name': 'Gemini 3 Flash Preview', 'description': 'Balanced speed and intelligence'},
            {'id': 'gemini-2.5-flash', 'name': 'Gemini 2.5 Flash', 'description': 'Fast and reliable (stable)'},
            {'id': 'gemini-2.5-pro', 'name': 'Gemini 2.5 Pro', 'description': 'Advanced reasoning (stable)'},
        ]

    @api.model
    def list_available_tools(self):
        """List all available tools (for debugging/admin purposes)."""
        try:
            tool_declarations, json_conversions = self._get_all_tools()
            return {
                'tools': [
                    {
                        'name': t['name'],
                        'description': t.get('description', ''),
                        'has_json_conversion': t['name'] in json_conversions
                    }
                    for t in tool_declarations
                ],
                'json_conversions': json_conversions
            }
        except Exception as e:
            _logger.exception(f"[MCP Chat] Error listing tools: {str(e)}")
            return {'error': str(e)}
