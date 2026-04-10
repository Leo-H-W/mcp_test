"""
Secure command execution module for Linux MCP Server.
Implements command whitelist validation and safe execution.
"""

import re
import shlex
import logging
import subprocess
from typing import List, Optional, Tuple
from dataclasses import dataclass
from datetime import datetime

from config import config

logger = logging.getLogger(__name__)


@dataclass
class ExecutionResult:
    """Result of a command execution."""
    success: bool
    stdout: str
    stderr: str
    exit_code: int
    execution_time_ms: float
    command: str
    truncated: bool = False
    error_message: Optional[str] = None


class CommandExecutor:
    """
    Secure command executor with whitelist validation.
    
    Features:
    - Command whitelist validation
    - Dangerous pattern detection
    - Execution timeout
    - Output size limiting
    - Argument validation
    """
    
    def __init__(self):
        self.allowed_commands = config.get_allowed_commands()
        self.blocked_commands = config.get_blocked_commands()
        self.dangerous_patterns = config.DANGEROUS_PATTERNS
        
        # Compile regex for dangerous pattern detection
        self._dangerous_regex = re.compile(
            '|'.join(re.escape(pattern) for pattern in self.dangerous_patterns),
            re.IGNORECASE
        )
    
    def execute(
        self,
        command: str,
        args: Optional[List[str]] = None,
        timeout: Optional[int] = None
    ) -> ExecutionResult:
        """
        Execute a command safely after validation.
        
        Args:
            command: The command to execute (e.g., "ls")
            args: List of arguments (e.g., ["-la", "/tmp"])
            timeout: Maximum execution time in seconds
            
        Returns:
            ExecutionResult with output and metadata
        """
        args = args or []
        timeout = min(timeout or config.DEFAULT_TIMEOUT, config.MAX_TIMEOUT)
        
        # Validate command
        validation_error = self._validate_command(command, args)
        if validation_error:
            logger.warning(f"Command validation failed: {validation_error}")
            return ExecutionResult(
                success=False,
                stdout="",
                stderr="",
                exit_code=-1,
                execution_time_ms=0.0,
                command=f"{command} {' '.join(args)}",
                error_message=validation_error
            )
        
        # Build full command
        full_command = [command] + args
        command_str = ' '.join(shlex.quote(arg) for arg in full_command)
        
        logger.info(f"Executing command: {command_str} (timeout: {timeout}s)")
        
        start_time = datetime.now()
        
        try:
            # Execute with subprocess
            result = subprocess.run(
                full_command,
                capture_output=True,
                text=True,
                timeout=timeout,
                shell=False,  # Never use shell=True for security
                cwd=None,
                env=None,  # Use clean environment
            )
            
            execution_time = (datetime.now() - start_time).total_seconds() * 1000
            
            # Process output (truncate if too large)
            stdout, stdout_truncated = self._truncate_output(result.stdout)
            stderr, stderr_truncated = self._truncate_output(result.stderr)
            
            logger.info(
                f"Command completed: exit_code={result.returncode}, "
                f"time={execution_time:.2f}ms, "
                f"stdout={len(stdout)} chars, stderr={len(stderr)} chars"
            )
            
            return ExecutionResult(
                success=result.returncode == 0,
                stdout=stdout,
                stderr=stderr,
                exit_code=result.returncode,
                execution_time_ms=execution_time,
                command=command_str,
                truncated=stdout_truncated or stderr_truncated
            )
            
        except subprocess.TimeoutExpired:
            execution_time = (datetime.now() - start_time).total_seconds() * 1000
            logger.warning(f"Command timed out after {timeout}s: {command_str}")
            return ExecutionResult(
                success=False,
                stdout="",
                stderr=f"Command execution timed out after {timeout} seconds",
                exit_code=-1,
                execution_time_ms=execution_time,
                command=command_str,
                error_message=f"Execution timeout (limit: {timeout}s)"
            )
            
        except FileNotFoundError:
            execution_time = (datetime.now() - start_time).total_seconds() * 1000
            logger.error(f"Command not found: {command}")
            return ExecutionResult(
                success=False,
                stdout="",
                stderr=f"Command not found: {command}",
                exit_code=-1,
                execution_time_ms=execution_time,
                command=command_str,
                error_message=f"Command '{command}' not found"
            )
            
        except Exception as e:
            execution_time = (datetime.now() - start_time).total_seconds() * 1000
            logger.exception(f"Command execution failed: {e}")
            return ExecutionResult(
                success=False,
                stdout="",
                stderr=str(e),
                exit_code=-1,
                execution_time_ms=execution_time,
                command=command_str,
                error_message=f"Execution error: {str(e)}"
            )
    
    def _validate_command(self, command: str, args: List[str]) -> Optional[str]:
        """
        Validate command against whitelist and security rules.
        
        Returns:
            Error message if invalid, None if valid
        """
        # Check if command is empty
        if not command or not command.strip():
            return "Command cannot be empty"
        
        command = command.strip()
        
        # Check for dangerous characters in command
        if self._dangerous_regex.search(command):
            return f"Command contains dangerous characters or patterns"
        
        # Check if command is in blocklist
        if command in self.blocked_commands:
            return f"Command '{command}' is blocked for security reasons"
        
        # Check if command is in whitelist
        if command not in self.allowed_commands:
            return f"Command '{command}' is not in the allowed commands list"
        
        # Validate arguments
        for arg in args:
            # Check for dangerous patterns in arguments
            if self._contains_dangerous_patterns(arg):
                return f"Argument contains dangerous patterns: {arg[:50]}"
            
            # Check for shell metacharacters
            if self._contains_shell_metacharacters(arg):
                return f"Argument contains shell metacharacters: {arg[:50]}"
        
        # Special validation for specific commands
        if command == "rm":
            # Check for rm -rf / or similar
            combined = ' '.join(args).lower()
            if '-rf /' in combined or '-rf /*' in combined or '--no-preserve-root' in combined:
                return "Dangerous rm command blocked"
        
        if command in ("ping", "ping6"):
            # Limit ping count
            combined = ' '.join(args)
            if '-c' not in combined and '--count' not in combined:
                return "Ping command must specify count with -c option"
        
        if command in ("curl", "wget"):
            # Check for dangerous URLs
            combined = ' '.join(args)
            if 'file://' in combined:
                return "file:// URLs are not allowed"
        
        return None
    
    def _contains_dangerous_patterns(self, arg: str) -> bool:
        """Check if argument contains dangerous shell patterns."""
        dangerous = [';', '&&', '||', '&', '|', '`', '$', '$(', '<', '>']
        return any(pattern in arg for pattern in dangerous)
    
    def _contains_shell_metacharacters(self, arg: str) -> bool:
        """Check if argument contains shell metacharacters."""
        # These should have been quoted properly by shlex
        # But double-check for safety
        metacharacters = set(';&|<>()$`\\"\'\n\r')
        return any(c in metacharacters for c in arg)
    
    def _truncate_output(self, output: str) -> Tuple[str, bool]:
        """
        Truncate output if it exceeds max size.
        
        Returns:
            Tuple of (truncated_output, was_truncated)
        """
        if len(output) <= config.MAX_OUTPUT_SIZE:
            return output, False
        
        truncated = output[:config.MAX_OUTPUT_SIZE]
        # Try to cut at a newline for cleaner output
        last_newline = truncated.rfind('\n')
        if last_newline > config.MAX_OUTPUT_SIZE * 0.8:
            truncated = truncated[:last_newline]
        
        notice = f"\n\n[OUTPUT TRUNCATED: showing {len(truncated)} of {len(output)} characters]"
        return truncated + notice, True
    
    def get_allowed_commands(self) -> List[str]:
        """Get list of allowed commands."""
        return sorted(list(self.allowed_commands))
    
    def is_command_allowed(self, command: str) -> bool:
        """Check if a command is allowed."""
        return command in self.allowed_commands and command not in self.blocked_commands


# Global executor instance
command_executor = CommandExecutor()
