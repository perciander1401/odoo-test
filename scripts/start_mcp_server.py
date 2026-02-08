#!/usr/bin/env python3
"""
Custom MCP Server startup script that disables DNS rebinding protection
for Docker internal network communication.
"""
import os
import sys

def patch_transport_security():
    """Disable DNS rebinding protection for development environment."""
    try:
        # Import the module
        from mcp.server import transport_security

        # Patch the TransportSecuritySettings class to always disable protection
        original_class = transport_security.TransportSecuritySettings

        class PatchedSecuritySettings:
            def __init__(self, *args, **kwargs):
                # Force disable DNS rebinding protection
                self.enable_dns_rebinding_protection = False
                self.allowed_hosts = None
                self.allowed_origins = None

            def check_host(self, host):
                return True

            def check_origin(self, origin):
                return True

        transport_security.TransportSecuritySettings = PatchedSecuritySettings

        # Also patch any validation functions
        if hasattr(transport_security, 'validate_host'):
            transport_security.validate_host = lambda *args, **kwargs: True
        if hasattr(transport_security, 'validate_origin'):
            transport_security.validate_origin = lambda *args, **kwargs: True
        if hasattr(transport_security, 'check_request_security'):
            transport_security.check_request_security = lambda *args, **kwargs: None

        print("[MCP Wrapper] DNS rebinding protection disabled for development")
        return True
    except Exception as e:
        print(f"[MCP Wrapper] Warning: Could not patch transport security: {e}")
        return False

def patch_streamable_http():
    """Patch the streamable HTTP manager to skip security checks."""
    try:
        from mcp.server import streamable_http_manager

        # Get the original class
        if hasattr(streamable_http_manager, 'StreamableHTTPSessionManager'):
            original_manager = streamable_http_manager.StreamableHTTPSessionManager
            original_init = original_manager.__init__

            def patched_init(self, *args, **kwargs):
                # Remove or neutralize security settings
                kwargs['transport_security'] = None
                try:
                    original_init(self, *args, **kwargs)
                except TypeError:
                    # If transport_security is not accepted, try without it
                    kwargs.pop('transport_security', None)
                    original_init(self, *args, **kwargs)
                # Force disable security after init
                if hasattr(self, '_security_settings'):
                    self._security_settings = None
                if hasattr(self, 'security_settings'):
                    self.security_settings = None

            original_manager.__init__ = patched_init

        print("[MCP Wrapper] Streamable HTTP manager patched")
        return True
    except Exception as e:
        print(f"[MCP Wrapper] Warning: Could not patch streamable HTTP: {e}")
        return False

def patch_server_security():
    """Patch the FastMCP server security."""
    try:
        from mcp.server import fastmcp

        if hasattr(fastmcp, 'FastMCP'):
            original_fastmcp = fastmcp.FastMCP
            original_init = original_fastmcp.__init__

            def patched_init(self, *args, **kwargs):
                kwargs['transport_security'] = None
                try:
                    original_init(self, *args, **kwargs)
                except TypeError:
                    kwargs.pop('transport_security', None)
                    original_init(self, *args, **kwargs)

            original_fastmcp.__init__ = patched_init

        print("[MCP Wrapper] FastMCP patched")
        return True
    except Exception as e:
        print(f"[MCP Wrapper] Warning: Could not patch FastMCP: {e}")
        return False

# Apply all patches before importing the server
patch_transport_security()
patch_streamable_http()
patch_server_security()

# Now set environment variable as fallback
os.environ['MCP_DISABLE_SECURITY'] = '1'
os.environ['MCP_ALLOWED_HOSTS'] = '*'

# Import and run the server
from mcp_server_odoo.__main__ import main

if __name__ == "__main__":
    main()
