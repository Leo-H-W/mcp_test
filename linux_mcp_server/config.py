"""
Configuration module for Linux MCP Server.
"""

import os
from typing import Set, Optional
from dotenv import load_dotenv

# Load environment variables
load_dotenv()


class Config:
    """Server configuration."""
    
    # Server settings
    HOST: str = os.getenv("HOST", "0.0.0.0")
    PORT: int = int(os.getenv("PORT", "8000"))
    
    # Security settings
    MAX_OUTPUT_SIZE: int = int(os.getenv("MAX_OUTPUT_SIZE", "102400"))  # 100KB
    DEFAULT_TIMEOUT: int = int(os.getenv("DEFAULT_TIMEOUT", "30"))  # seconds
    MAX_TIMEOUT: int = int(os.getenv("MAX_TIMEOUT", "300"))  # seconds
    
    # Logging
    LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO")
    LOG_FILE: Optional[str] = os.getenv("LOG_FILE") or None
    
    # Redis settings (optional, for distributed storage)
    REDIS_URL: Optional[str] = os.getenv("REDIS_URL")
    
    # API Key prefix
    API_KEY_PREFIX: str = "lnx_"
    API_KEY_LENGTH: int = 32
    
    # Default allowed commands (whitelist)
    DEFAULT_ALLOWED_COMMANDS: Set[str] = {
        # File operations
        "ls", "cat", "head", "tail", "find", "grep", "wc", "diff",
        "less", "more", "touch", "mkdir", "rmdir", "mv", "cp",
        "basename", "dirname", "realpath", "readlink", "stat",
        
        # System information
        "pwd", "uname", "df", "du", "free", "ps", "uptime", "who",
        "w", "last", "hostname", "arch", "nproc", "env", "printenv",
        
        # Network (read-only)
        "ping", "curl", "wget", "netstat", "ss", "ifconfig", "ip",
        "host", "nslookup", "dig", "whois", "traceroute", "tracepath",
        
        # Text processing
        "echo", "sort", "uniq", "awk", "sed", "cut", "tr", "rev",
        "head", "tail", "split", "csplit", "paste", "join", "comm",
        "strings", "nl", "fold", "fmt", "expand", "unexpand",
        
        # Compression
        "tar", "gzip", "gunzip", "zcat", "bz2", "bunzip2", "bzcat",
        "zip", "unzip", "zipinfo", "xz", "unxz", "xzcat",
        
        # Other utilities
        "which", "whereis", "file", "date", "whoami", "id", "groups",
        "seq", "shuf", "factor", "wc", "bc", "expr", "test", "true", "false",
        "yes", "no", "tee", "xargs", "timeout", "time",
        
        # Version control (read-only)
        "git", "svn",
        
        # Development tools
        "python3", "python", "pip", "pip3", "node", "npm", "go", "rustc",
        "javac", "java", "gcc", "g++", "make", "cmake",
    }
    
    # Default blocked commands (blacklist - dangerous commands)
    DEFAULT_BLOCKED_COMMANDS: Set[str] = {
        # Privilege escalation
        "sudo", "su", "doas", "pkexec",
        
        # Authentication/Password
        "passwd", "chpasswd", "usermod", "useradd", "userdel",
        "groupmod", "groupadd", "groupdel",
        
        # File system dangerous operations
        "mkfs", "mkswap", "fsck", "mount", "umount", "losetup",
        "fdisk", "gdisk", "parted", "sfdisk", "partprobe",
        
        # Disk operations
        "dd", "dcfldd",
        
        # System shutdown/reboot
        "shutdown", "reboot", "halt", "poweroff", "init", "systemctl",
        
        # Kernel modules
        "insmod", "rmmod", "modprobe", "lsmod", "modinfo",
        
        # Network dangerous
        "iptables", "ip6tables", "nft", "tc", "ipset",
        
        # Process signals
        "kill", "killall", "pkill", "xkill",
        
        # Shells (prevent shell escapes)
        "bash", "sh", "zsh", "fish", "csh", "tcsh", "ksh",
        
        # Remote access
        "ssh", "telnet", "nc", "netcat", "ncat",
        
        # File transfer dangerous
        "scp", "sftp", "ftp", "tftp",
    }
    
    # Dangerous patterns (will be rejected)
    DANGEROUS_PATTERNS: list = [
        ";",           # Command separator
        "&&",          # AND operator
        "||",          # OR operator
        "|",           # Pipe (unless in allowed context)
        "&",           # Background execution
        "$",           # Variable expansion
        "`",           # Command substitution
        "$()",         # Command substitution
        "<",           # Input redirection
        ">",           # Output redirection (write)
        ">>",          # Output redirection (append)
        "rm -rf /",    # Delete root
        "rm -rf /*",   # Delete all files
        ":(){ :|:& };:",  # Fork bomb
    ]
    
    @classmethod
    def get_allowed_commands(cls) -> Set[str]:
        """Get the set of allowed commands."""
        custom = os.getenv("CUSTOM_ALLOWED_COMMANDS", "")
        if custom:
            return set(cmd.strip() for cmd in custom.split(",") if cmd.strip())
        return cls.DEFAULT_ALLOWED_COMMANDS
    
    @classmethod
    def get_blocked_commands(cls) -> Set[str]:
        """Get the set of blocked commands."""
        custom = os.getenv("CUSTOM_BLOCKED_COMMANDS", "")
        if custom:
            extra = set(cmd.strip() for cmd in custom.split(",") if cmd.strip())
            return cls.DEFAULT_BLOCKED_COMMANDS | extra
        return cls.DEFAULT_BLOCKED_COMMANDS


# Global config instance
config = Config()
