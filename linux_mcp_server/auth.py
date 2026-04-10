"""
API Key authentication module for Linux MCP Server.
Implements pairing-based authentication with MD5 hashing and expiry support.

Workflow:
1. Client applies for a key (linux_apply_for_key) -> gets plaintext key
2. Client pairs with the key (linux_pair) -> key consumed, client_id authorized
3. Client uses client_id for subsequent requests until key expires
"""

import secrets
import hashlib
import logging
from typing import Set, Optional, Dict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from threading import Lock

try:
    import redis
    REDIS_AVAILABLE = True
except ImportError:
    REDIS_AVAILABLE = False

from config import config

logger = logging.getLogger(__name__)


@dataclass
class APIKeyRecord:
    """Record of an API Key with MD5 hash and expiry."""
    key_hash: str           # MD5 hash of the key (not stored in plaintext)
    created_at: datetime = field(default_factory=datetime.now)
    expires_at: Optional[datetime] = None  # None means permanent
    used_at: Optional[datetime] = None
    paired_client_id: Optional[str] = None  # Client that paired with this key
    
    def is_expired(self) -> bool:
        """Check if the key has expired."""
        if self.expires_at is None:
            return False  # Permanent key
        return datetime.now() > self.expires_at
    
    def get_ttl_seconds(self) -> Optional[int]:
        """Get remaining time to live in seconds. None if permanent or expired."""
        if self.expires_at is None:
            return None  # Permanent
        if self.is_expired():
            return 0
        return int((self.expires_at - datetime.now()).total_seconds())


@dataclass
class PairedClient:
    """Record of a paired client."""
    client_id: str
    key_hash: str           # Which key was used for pairing
    paired_at: datetime = field(default_factory=datetime.now)
    last_used_at: Optional[datetime] = None
    
    def is_active(self, key_record: Optional[APIKeyRecord]) -> bool:
        """Check if client is still active (key not expired)."""
        if key_record is None:
            return False  # Key record deleted
        return not key_record.is_expired()


class AuthManager:
    """
    Manages API Keys and paired clients.
    
    Authentication Flow:
    1. Client calls apply_for_key() -> gets plaintext key
    2. Client calls pair() with key + client_id -> key consumed, client authorized
    3. Client uses client_id for subsequent requests
    
    Features:
    - Keys are stored as MD5 hashes (plaintext never stored)
    - Support for expiry time (30 minutes to permanent)
    - One-time key use, but paired clients can reuse until expiry
    - Supports both in-memory storage and Redis for distributed setups.
    """
    
    # Minimum and maximum expiry in minutes
    MIN_EXPIRY_MINUTES = 30
    MAX_EXPIRY_MINUTES = 525600  # 1 year
    
    def __init__(self):
        # Store key records by key_hash
        self._key_records: Dict[str, APIKeyRecord] = {}
        # Store paired clients by client_id
        self._paired_clients: Dict[str, PairedClient] = {}
        self._lock = Lock()
        self._redis_client = None
        
        # Initialize Redis if configured
        if config.REDIS_URL and REDIS_AVAILABLE:
            try:
                self._redis_client = redis.from_url(config.REDIS_URL)
                self._redis_client.ping()
                logger.info("Redis connection established")
            except Exception as e:
                logger.warning(f"Redis connection failed: {e}. Using in-memory storage.")
                self._redis_client = None
    
    @staticmethod
    def _hash_key(api_key: str) -> str:
        """Compute MD5 hash of the API Key."""
        return hashlib.md5(api_key.encode('utf-8')).hexdigest()
    
    def apply_for_key(
        self,
        expiry_minutes: Optional[int] = None,
        client_id: Optional[str] = None
    ) -> tuple[str, APIKeyRecord]:
        """
        Apply for a new API Key with optional expiry time.
        
        Args:
            expiry_minutes: Expiry time in minutes (30 to 525600), None for permanent
            client_id: Optional client identifier for tracking
            
        Returns:
            Tuple of (plaintext_api_key, key_record)
            
        Raises:
            ValueError: If expiry_minutes is out of valid range
        """
        # Validate expiry
        if expiry_minutes is not None:
            if expiry_minutes < self.MIN_EXPIRY_MINUTES:
                raise ValueError(
                    f"Expiry time must be at least {self.MIN_EXPIRY_MINUTES} minutes, "
                    f"got {expiry_minutes}"
                )
            if expiry_minutes > self.MAX_EXPIRY_MINUTES:
                raise ValueError(
                    f"Expiry time cannot exceed {self.MAX_EXPIRY_MINUTES} minutes (1 year), "
                    f"got {expiry_minutes}"
                )
        
        # Generate random key
        random_part = secrets.token_hex(config.API_KEY_LENGTH // 2)
        api_key = f"{config.API_KEY_PREFIX}{random_part}"
        
        # Compute hash
        key_hash = self._hash_key(api_key)
        
        # Calculate expiry
        expires_at = None
        if expiry_minutes is not None:
            expires_at = datetime.now() + timedelta(minutes=expiry_minutes)
        
        # Create record
        record = APIKeyRecord(
            key_hash=key_hash,
            expires_at=expires_at
        )
        
        # Store by hash
        with self._lock:
            self._key_records[key_hash] = record
        
        # Store in Redis if available
        if self._redis_client:
            try:
                data = {
                    "created_at": record.created_at.isoformat(),
                    "used": "false",
                    "paired": "false",
                    "created_by": client_id or "unknown"
                }
                if expires_at:
                    data["expires_at"] = expires_at.isoformat()
                
                ttl = None
                if expiry_minutes:
                    ttl = expiry_minutes * 60
                
                self._redis_client.hset(f"api_key_hash:{key_hash}", mapping=data)
                if ttl:
                    self._redis_client.expire(f"api_key_hash:{key_hash}", ttl)
            except Exception as e:
                logger.error(f"Redis error during key creation: {e}")
        
        expiry_str = f"expires in {expiry_minutes} minutes" if expiry_minutes else "permanent"
        logger.info(
            f"New API Key applied: hash={key_hash[:16]}..., "
            f"type={expiry_str}, by={client_id or 'unknown'}"
        )
        
        return api_key, record
    
    def generate_key(self) -> str:
        """Generate a new permanent API Key (backward compatible)."""
        api_key, _ = self.apply_for_key(expiry_minutes=None)
        return api_key
    
    def pair_client(self, api_key: str, client_id: str) -> APIKeyRecord:
        """
        Pair a client with an API Key.
        
        This consumes the API Key (marks it as used) and authorizes the client_id
        for subsequent requests until the key expires.
        
        Args:
            api_key: The plaintext API Key to use for pairing
            client_id: Unique identifier for the client
            
        Returns:
            APIKeyRecord if pairing successful
            
        Raises:
            ValueError: If key format is invalid or not found
            RuntimeError: If key has already been used/paired or expired
        """
        if not client_id or not client_id.strip():
            raise ValueError("client_id cannot be empty")
        
        client_id = client_id.strip()
        
        # Validate key format
        if not self._is_valid_format(api_key):
            logger.warning(f"Invalid API Key format from client {client_id}")
            raise ValueError("Invalid API Key format")
        
        # Compute hash
        key_hash = self._hash_key(api_key)
        
        # Get record
        record = self._get_key_record(key_hash)
        if record is None:
            logger.warning(f"API Key not found for client {client_id}")
            raise ValueError("Invalid API Key (not found)")
        
        # Check if expired
        if record.is_expired():
            logger.warning(f"API Key expired for client {client_id}")
            raise RuntimeError("API Key has expired")
        
        # Check if already used/paired
        if record.paired_client_id is not None:
            logger.warning(f"API Key already paired by {record.paired_client_id}, client {client_id} rejected")
            raise RuntimeError("API Key has already been paired with another client")
        
        # Mark as used and pair with client
        record.used_at = datetime.now()
        record.paired_client_id = client_id
        
        # Create paired client record
        paired_client = PairedClient(
            client_id=client_id,
            key_hash=key_hash
        )
        
        with self._lock:
            self._paired_clients[client_id] = paired_client
        
        # Update Redis
        if self._redis_client:
            try:
                self._redis_client.hset(
                    f"api_key_hash:{key_hash}",
                    mapping={
                        "used": "true",
                        "paired": "true",
                        "paired_at": record.used_at.isoformat(),
                        "paired_client_id": client_id
                    }
                )
                self._redis_client.hset(
                    f"paired_client:{client_id}",
                    mapping={
                        "client_id": client_id,
                        "key_hash": key_hash,
                        "paired_at": paired_client.paired_at.isoformat()
                    }
                )
                # Set same TTL as key
                ttl = record.get_ttl_seconds()
                if ttl:
                    self._redis_client.expire(f"paired_client:{client_id}", ttl)
            except Exception as e:
                logger.error(f"Redis error during pairing: {e}")
        
        logger.info(
            f"Client paired successfully: client_id={client_id}, "
            f"key_hash={key_hash[:16]}..., expires={record.expires_at or 'never'}"
        )
        
        return record
    
    def authenticate(
        self,
        api_key: Optional[str] = None,
        client_id: Optional[str] = None
    ) -> tuple[bool, Optional[str], Optional[APIKeyRecord]]:
        """
        Authenticate a request using either API Key or paired client_id.
        
        Args:
            api_key: Optional plaintext API Key (for one-time use)
            client_id: Optional paired client identifier (for repeated use)
            
        Returns:
            Tuple of (success, error_message, key_record)
            - success: True if authenticated
            - error_message: Error description if failed
            - key_record: The key record if authenticated
        """
        # Try client_id first (preferred for repeated use)
        if client_id:
            paired_client = self._get_paired_client(client_id)
            if paired_client:
                key_record = self._get_key_record(paired_client.key_hash)
                if key_record and not key_record.is_expired():
                    # Update last used time
                    paired_client.last_used_at = datetime.now()
                    return True, None, key_record
                elif key_record and key_record.is_expired():
                    return False, f"Client session expired (key expired at {key_record.expires_at})", None
                else:
                    return False, "Client session invalid (key record not found)", None
            else:
                return False, f"Client not paired: {client_id}", None
        
        # Try API Key (one-time use)
        if api_key:
            try:
                record = self._consume_key(api_key)
                return True, None, record
            except ValueError as e:
                return False, str(e), None
            except RuntimeError as e:
                return False, str(e), None
        
        return False, "Authentication required: provide api_key or client_id", None
    
    def _consume_key(self, api_key: str) -> APIKeyRecord:
        """
        Consume an API Key (one-time use without pairing).
        
        Args:
            api_key: The plaintext API Key
            
        Returns:
            APIKeyRecord if valid
            
        Raises:
            ValueError: If key format is invalid or not found
            RuntimeError: If key has already been used or expired
        """
        # Validate format
        if not self._is_valid_format(api_key):
            raise ValueError("Invalid API Key format")
        
        key_hash = self._hash_key(api_key)
        
        # Get record
        record = self._get_key_record(key_hash)
        if record is None:
            raise ValueError("Invalid API Key (not found)")
        
        # Check if expired
        if record.is_expired():
            raise RuntimeError("API Key has expired")
        
        # Check if already paired (should use client_id instead)
        if record.paired_client_id is not None:
            raise RuntimeError(f"API Key already paired with client: {record.paired_client_id}. Use client_id instead.")
        
        # Check if already consumed
        if record.used_at is not None:
            raise RuntimeError("API Key has already been used")
        
        # Mark as used
        record.used_at = datetime.now()
        
        # Update Redis
        if self._redis_client:
            try:
                self._redis_client.hset(
                    f"api_key_hash:{key_hash}",
                    mapping={
                        "used": "true",
                        "used_at": record.used_at.isoformat()
                    }
                )
            except Exception as e:
                logger.error(f"Redis error: {e}")
        
        logger.info(f"API Key consumed directly (no pairing): hash={key_hash[:16]}...")
        
        return record
    
    def _get_key_record(self, key_hash: str) -> Optional[APIKeyRecord]:
        """Get key record by hash."""
        # Check memory first
        with self._lock:
            if key_hash in self._key_records:
                return self._key_records[key_hash]
        
        # Check Redis
        if self._redis_client:
            try:
                data = self._redis_client.hgetall(f"api_key_hash:{key_hash}")
                if data:
                    # Parse expiry
                    expires_at = None
                    expires_val = data.get(b"expires_at") or data.get("expires_at")
                    if expires_val:
                        if isinstance(expires_val, bytes):
                            expires_val = expires_val.decode()
                        expires_at = datetime.fromisoformat(expires_val)
                    
                    # Parse paired client
                    paired_client = None
                    paired_val = data.get(b"paired_client_id") or data.get("paired_client_id")
                    if paired_val:
                        if isinstance(paired_val, bytes):
                            paired_val = paired_val.decode()
                        paired_client = paired_val
                    
                    # Parse used time
                    used_at = None
                    used_val = data.get(b"used_at") or data.get("used_at")
                    if used_val:
                        if isinstance(used_val, bytes):
                            used_val = used_val.decode()
                        used_at = datetime.fromisoformat(used_val)
                    
                    record = APIKeyRecord(
                        key_hash=key_hash,
                        expires_at=expires_at,
                        paired_client_id=paired_client,
                        used_at=used_at
                    )
                    
                    # Sync to memory
                    with self._lock:
                        self._key_records[key_hash] = record
                    return record
            except Exception as e:
                logger.error(f"Redis error during record retrieval: {e}")
        
        return None
    
    def _get_paired_client(self, client_id: str) -> Optional[PairedClient]:
        """Get paired client by client_id."""
        # Check memory first
        with self._lock:
            if client_id in self._paired_clients:
                return self._paired_clients[client_id]
        
        # Check Redis
        if self._redis_client:
            try:
                data = self._redis_client.hgetall(f"paired_client:{client_id}")
                if data:
                    key_hash = (data.get(b"key_hash") or data.get("key_hash"))
                    if isinstance(key_hash, bytes):
                        key_hash = key_hash.decode()
                    
                    paired_at = None
                    paired_val = data.get(b"paired_at") or data.get("paired_at")
                    if paired_val:
                        if isinstance(paired_val, bytes):
                            paired_val = paired_val.decode()
                        paired_at = datetime.fromisoformat(paired_val)
                    
                    client = PairedClient(
                        client_id=client_id,
                        key_hash=key_hash,
                        paired_at=paired_at or datetime.now()
                    )
                    
                    # Sync to memory
                    with self._lock:
                        self._paired_clients[client_id] = client
                    return client
            except Exception as e:
                logger.error(f"Redis error during client retrieval: {e}")
        
        return None
    
    def _is_valid_format(self, api_key: str) -> bool:
        """Check if API Key has valid format."""
        if not api_key or not isinstance(api_key, str):
            return False
        
        if not api_key.startswith(config.API_KEY_PREFIX):
            return False
        
        expected_length = len(config.API_KEY_PREFIX) + config.API_KEY_LENGTH
        if len(api_key) != expected_length:
            return False
        
        hex_part = api_key[len(config.API_KEY_PREFIX):]
        try:
            int(hex_part, 16)
            return True
        except ValueError:
            return False
    
    def get_stats(self) -> dict:
        """Get usage statistics."""
        with self._lock:
            total_keys = len(self._key_records)
            paired_keys = sum(1 for r in self._key_records.values() if r.paired_client_id is not None)
            expired_keys = sum(1 for r in self._key_records.values() 
                             if r.expires_at is not None and r.is_expired())
            permanent_keys = sum(1 for r in self._key_records.values() if r.expires_at is None)
            total_paired_clients = len(self._paired_clients)
        
        stats = {
            "total_keys": total_keys,
            "paired_keys": paired_keys,
            "expired_keys": expired_keys,
            "permanent_keys": permanent_keys,
            "temporary_keys": total_keys - permanent_keys - expired_keys,
            "paired_clients": total_paired_clients,
            "storage_mode": "redis" if self._redis_client else "memory"
        }
        
        return stats
    
    def cleanup_expired(self) -> int:
        """Clean up expired keys and clients."""
        removed_keys = 0
        removed_clients = 0
        
        with self._lock:
            # Find expired keys
            expired_hashes = [
                h for h, r in self._key_records.items()
                if r.is_expired()
            ]
            for h in expired_hashes:
                del self._key_records[h]
                removed_keys += 1
            
            # Find clients of expired keys
            expired_clients = []
            for client_id, client in self._paired_clients.items():
                key_record = self._key_records.get(client.key_hash)
                if key_record is None or key_record.is_expired():
                    expired_clients.append(client_id)
            
            for client_id in expired_clients:
                del self._paired_clients[client_id]
                removed_clients += 1
        
        if removed_keys > 0 or removed_clients > 0:
            logger.info(f"Cleaned up {removed_keys} expired keys and {removed_clients} expired clients")
        
        return removed_keys + removed_clients


# Global auth manager instance
auth_manager = AuthManager()
