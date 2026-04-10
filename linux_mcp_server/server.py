#!/usr/bin/env python3
"""
Linux MCP Server - A secure Linux command execution MCP server.

This server provides tools to execute safe Linux commands with one-time use API Key authentication.

Usage:
    python server.py                          # Run server with default settings
    python server.py --generate-key           # Generate a new API Key
    python server.py --host 0.0.0.0 --port 8080  # Custom host/port
"""

import json
import logging
import argparse
from typing import Optional, List
from enum import Enum
from datetime import datetime

from pydantic import BaseModel, Field, ConfigDict, field_validator
from mcp.server.fastmcp import FastMCP

from config import config
from auth import api_key_manager
from executor import command_executor

# Configure logging
logging.basicConfig(
    level=getattr(logging, config.LOG_LEVEL.upper()),
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler(config.LOG_FILE) if config.LOG_FILE else logging.NullHandler()
    ]
)
logger = logging.getLogger(__name__)

# Initialize MCP server
mcp = FastMCP("linux_mcp")


class ResponseFormat(str, Enum):
    """Output format for tool responses."""
    MARKDOWN = "markdown"
    JSON = "json"


class LinuxExecuteInput(BaseModel):
    """Input model for linux_execute tool."""
    model_config = ConfigDict(
        str_strip_whitespace=True,
        validate_assignment=True,
        extra='forbid'
    )
    
    api_key: str = Field(
        ...,
        description="One-time use API Key (format: lnx_<32_hex_chars>)",
        min_length=36,
        max_length=36,
        pattern=r'^lnx_[a-f0-9]{32}$'
    )
    command: str = Field(
        ...,
        description="Linux command to execute (e.g., 'ls', 'cat', 'pwd')",
        min_length=1,
        max_length=100
    )
    args: Optional[List[str]] = Field(
        default_factory=list,
        description="Command arguments as a list (e.g., ['-la', '/tmp'])",
        max_length=50
    )
    timeout: Optional[int] = Field(
        default=30,
        description="Maximum execution time in seconds (1-300)",
        ge=1,
        le=300
    )
    response_format: ResponseFormat = Field(
        default=ResponseFormat.JSON,
        description="Output format: 'json' or 'markdown'"
    )
    
    @field_validator('args', mode='before')
    @classmethod
    def validate_args(cls, v):
        if v is None:
            return []
        return v
    
    @field_validator('command')
    @classmethod
    def validate_command(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Command cannot be empty")
        # Check for dangerous characters
        dangerous = [';', '|', '&', '$', '`', '<', '>']
        for char in dangerous:
            if char in v:
                raise ValueError(f"Command contains dangerous character: {char}")
        return v


class ListCommandsInput(BaseModel):
    """Input model for list_commands tool."""
    model_config = ConfigDict(
        str_strip_whitespace=True,
        validate_assignment=True,
        extra='forbid'
    )
    
    api_key: str = Field(
        ...,
        description="One-time use API Key",
        min_length=36,
        max_length=36,
        pattern=r'^lnx_[a-f0-9]{32}$'
    )
    search: Optional[str] = Field(
        default=None,
        description="Optional search term to filter commands",
        max_length=50
    )


@mcp.tool(
    name="linux_execute",
    annotations={
        "title": "Execute Linux Command",
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": False,
        "openWorldHint": True
    }
)
async def linux_execute(params: LinuxExecuteInput) -> str:
    """
    Execute a safe Linux command with one-time use API Key authentication.
    
    This tool allows execution of pre-approved Linux commands in a secure sandboxed
    environment. Each API Key can only be used once for security.
    
    Allowed commands include:
    - File operations: ls, cat, head, tail, find, grep, wc, diff, etc.
    - System info: pwd, uname, df, du, free, ps, uptime, etc.
    - Network: ping, curl, wget, netstat, ss (with restrictions)
    - Text processing: echo, sort, uniq, awk, sed, cut, tr, etc.
    - Compression: tar, gzip, zip, unzip, etc.
    
    Blocked commands (security):
    - sudo, su, passwd (privilege escalation)
    - rm -rf /, mkfs, fdisk (destructive operations)
    - ssh, telnet, nc (remote access)
    - kill, killall (process termination)
    
    Args:
        params (LinuxExecuteInput): Validated input parameters containing:
            - api_key (str): One-time use API Key (format: lnx_<32_hex_chars>)
            - command (str): Linux command to execute (e.g., 'ls', 'cat')
            - args (List[str]): Command arguments (e.g., ['-la', '/tmp'])
            - timeout (int): Maximum execution time (1-300 seconds, default: 30)
            - response_format (ResponseFormat): Output format ('json' or 'markdown')
    
    Returns:
        str: JSON or Markdown formatted response containing:
            
            Success response:
            {
                "success": true,
                "stdout": "Command output...",
                "stderr": "Error output...",
                "exit_code": 0,
                "execution_time_ms": 123.45,
                "command": "ls -la /tmp",
                "truncated": false,
                "api_key_consumed": true
            }
            
            Error response:
            {
                "success": false,
                "stdout": "",
                "stderr": "Error message",
                "exit_code": -1,
                "error_message": "Detailed error description",
                "api_key_consumed": true
            }
    
    Examples:
        - List directory: api_key="lnx_...", command="ls", args=["-la", "/tmp"]
        - View file: api_key="lnx_...", command="cat", args=["/etc/os-release"]
        - Check disk: api_key="lnx_...", command="df", args=["-h"]
        - Search text: api_key="lnx_...", command="grep", args=["error", "/var/log/syslog"]
    
    Error Handling:
        - Invalid API Key format: Returns error with 401 status
        - API Key already used: Returns error with 403 status
        - Command not allowed: Returns error with 403 status
        - Execution timeout: Returns error after timeout period
        - Command not found: Returns error with helpful message
    """
    start_time = datetime.now()
    
    try:
        # Validate and consume API Key
        api_key_manager.validate_and_consume(params.api_key)
        
    except ValueError as e:
        logger.warning(f"API Key validation failed: {e}")
        error_response = {
            "success": False,
            "stdout": "",
            "stderr": f"Authentication failed: {str(e)}",
            "exit_code": -1,
            "error_message": str(e),
            "api_key_consumed": False
        }
        return json.dumps(error_response, indent=2)
        
    except RuntimeError as e:
        logger.warning(f"API Key already used: {e}")
        error_response = {
            "success": False,
            "stdout": "",
            "stderr": f"Authentication failed: {str(e)}",
            "exit_code": -1,
            "error_message": str(e),
            "api_key_consumed": False
        }
        return json.dumps(error_response, indent=2)
    
    # Execute the command
    result = command_executor.execute(
        command=params.command,
        args=params.args,
        timeout=params.timeout
    )
    
    # Build response
    response = {
        "success": result.success,
        "stdout": result.stdout,
        "stderr": result.stderr,
        "exit_code": result.exit_code,
        "execution_time_ms": round(result.execution_time_ms, 2),
        "command": result.command,
        "truncated": result.truncated,
        "api_key_consumed": True
    }
    
    if result.error_message:
        response["error_message"] = result.error_message
    
    # Format output
    if params.response_format == ResponseFormat.MARKDOWN:
        return _format_markdown(response)
    else:
        return json.dumps(response, indent=2)


@mcp.tool(
    name="linux_list_commands",
    annotations={
        "title": "List Available Commands",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False
    }
)
async def linux_list_commands(params: ListCommandsInput) -> str:
    """
    List all available Linux commands that can be executed.
    
    This tool returns the list of pre-approved commands that are allowed
    for execution through the linux_execute tool. Each API Key can only
    be used once.
    
    Args:
        params (ListCommandsInput): Validated input parameters containing:
            - api_key (str): One-time use API Key
            - search (Optional[str]): Filter commands by search term
    
    Returns:
        str: JSON formatted response containing:
            {
                "success": true,
                "commands": ["ls", "cat", "pwd", ...],
                "total": 50,
                "api_key_consumed": true
            }
    
    Examples:
        - List all: api_key="lnx_..."
        - Search file: api_key="lnx_...", search="file"
        - Search network: api_key="lnx_...", search="net"
    """
    try:
        # Validate and consume API Key
        api_key_manager.validate_and_consume(params.api_key)
        
    except (ValueError, RuntimeError) as e:
        error_response = {
            "success": False,
            "commands": [],
            "total": 0,
            "error_message": str(e),
            "api_key_consumed": False
        }
        return json.dumps(error_response, indent=2)
    
    # Get commands
    commands = command_executor.get_allowed_commands()
    
    # Filter if search term provided
    if params.search:
        search_lower = params.search.lower()
        commands = [cmd for cmd in commands if search_lower in cmd.lower()]
    
    response = {
        "success": True,
        "commands": commands,
        "total": len(commands),
        "api_key_consumed": True
    }
    
    return json.dumps(response, indent=2)


def _format_markdown(response: dict) -> str:
    """Format response as Markdown."""
    lines = [
        "# Linux Command Execution Result",
        "",
        f"**Command:** `{response['command']}`",
        f"**Success:** {'✅' if response['success'] else '❌'}",
        f"**Exit Code:** {response['exit_code']}",
        f"**Execution Time:** {response['execution_time_ms']}ms",
        ""
    ]
    
    if response['stdout']:
        lines.extend([
            "## Standard Output",
            "```",
            response['stdout'],
            "```",
            ""
        ])
    
    if response['stderr']:
        lines.extend([
            "## Standard Error",
            "```",
            response['stderr'],
            "```",
            ""
        ])
    
    if response.get('truncated'):
        lines.append("*⚠️ Output was truncated due to size limits*")
    
    if response.get('error_message'):
        lines.extend([
            "",
            f"**Error:** {response['error_message']}"
        ])
    
    lines.append(f"\n*API Key consumed: {response['api_key_consumed']}*")
    
    return "\n".join(lines)


def generate_api_key(expiry_minutes: Optional[int] = None) -> str:
    """
    Generate a new API Key and print it.
    
    Args:
        expiry_minutes: Optional expiry time in minutes (30 to 525600), None for permanent
    """
    try:
        api_key, record = api_key_manager.apply_for_key(expiry_minutes=expiry_minutes)
    except ValueError as e:
        print(f"Error: {e}", file=__import__('sys').stderr)
        return ""
    
    expiry_str = "Permanent"
    if record.expires_at:
        duration = record.expires_at - record.created_at
        hours = duration.total_seconds() / 3600
        if hours < 1:
            expiry_str = f"{int(duration.total_seconds() / 60)} minutes"
        elif hours < 24:
            expiry_str = f"{int(hours)} hours"
        else:
            expiry_str = f"{int(hours / 24)} days"
    
    print("=" * 60)
    print("New API Key Generated")
    print("=" * 60)
    print(f"\n{api_key}\n")
    print("=" * 60)
    print("Key Details:")
    print(f"  - Type: {expiry_str}")
    print(f"  - Created: {record.created_at.strftime('%Y-%m-%d %H:%M:%S')}")
    if record.expires_at:
        print(f"  - Expires: {record.expires_at.strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"  - Hash: {record.key_hash[:16]}...")
    print()
    print("IMPORTANT:")
    print("- This key can ONLY be used ONCE")
    print("- COPY IT NOW - it will never be shown again!")
    print("- Format: lnx_<32 hexadecimal characters>")
    print("=" * 60)
    return api_key


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Linux MCP Server - Secure Linux command execution",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s                                      # Run server (default: localhost:8000)
  %(prog)s --generate-key                       # Generate a permanent API Key
  %(prog)s --generate-key --expiry-minutes 60   # Generate a 1-hour key
  %(prog)s --host 0.0.0.0 --port 8080           # Run on all interfaces, port 8080
  %(prog)s --list-commands                      # Show allowed commands
        """
    )
    
    parser.add_argument(
        '--host',
        default=config.HOST,
        help=f'Server host (default: {config.HOST})'
    )
    parser.add_argument(
        '--port',
        type=int,
        default=config.PORT,
        help=f'Server port (default: {config.PORT})'
    )
    parser.add_argument(
        '--generate-key',
        action='store_true',
        help='Generate a new API Key and exit'
    )
    parser.add_argument(
        '--expiry-minutes',
        type=int,
        default=None,
        help='Key expiry time in minutes (30 to 525600). Default: permanent'
    )
    parser.add_argument(
        '--list-commands',
        action='store_true',
        help='List all allowed commands and exit'
    )
    parser.add_argument(
        '--version',
        action='version',
        version='%(prog)s 1.1.0'
    )
    
    args = parser.parse_args()
    
    if args.generate_key:
        generate_api_key(expiry_minutes=args.expiry_minutes)
        return
    
    if args.list_commands:
        commands = command_executor.get_allowed_commands()
        print("=" * 60)
        print("Allowed Linux Commands")
        print("=" * 60)
        print()
        for i, cmd in enumerate(commands, 1):
            print(f"  {i:3}. {cmd}")
        print()
        print(f"Total: {len(commands)} commands")
        print("=" * 60)
        return
    
    # Run server
    logger.info(f"Starting Linux MCP Server on {args.host}:{args.port}")
    logger.info(f"Log level: {config.LOG_LEVEL}")
    logger.info(f"Max output size: {config.MAX_OUTPUT_SIZE} bytes")
    logger.info(f"Default timeout: {config.DEFAULT_TIMEOUT}s")
    
    try:
        mcp.run(transport="streamable_http", host=args.host, port=args.port)
    except KeyboardInterrupt:
        logger.info("Server stopped by user")
    except Exception as e:
        logger.exception(f"Server error: {e}")
        raise


if __name__ == "__main__":
    main()
