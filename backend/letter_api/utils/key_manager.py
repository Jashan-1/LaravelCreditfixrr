# utils/key_manager.py

import os
import redis
from threading import Lock
from itertools import cycle
import logging

logger = logging.getLogger(__name__)

class GroqKeyManager:
    """
    Manages and rotates Groq API keys from environment variables.
    This is a thread-safe singleton.
    """
    _instance = None
    _lock = Lock()

    def __new__(cls):
        with cls._lock:
            if cls._instance is None:
                cls._instance = super(GroqKeyManager, cls).__new__(cls)
                cls._instance._initialized = False
        return cls._instance

    def __init__(self):
        if self._initialized:
            return
        with self._lock:
            if self._initialized:
                return
            self.keys = self._load_keys()
            if not self.keys:
                raise ValueError("No Groq API keys found. Set them as GROQ_API_KEY_1, GROQ_API_KEY_2, etc.")
            
            logger.info(f"Loaded {len(self.keys)} Groq API keys for rotation.")
            self.key_cycler = cycle(self.keys)
            self._initialized = True

    def _load_keys(self) -> list[str]:
        """Loads keys from environment variables matching the GROQ_API_KEY_<n> pattern."""
        keys = []
        i = 1
        while True:
            key = os.getenv(f"GROQ_API_KEY_{i}")
            if key:
                keys.append(key)
                i += 1
            else:
                break
        return list(dict.fromkeys(keys)) # Return unique keys

    def get_key(self) -> str:
        """Retrieves the next API key in a round-robin fashion."""
        with self._lock:
            key = next(self.key_cycler)
            logger.info(f"[KeyManager] Providing rotated Groq API key: {key[:12]}...")
            return key

class MistralKeyManager:
    _inst = None
    _lock = Lock()

    def __new__(cls):
        with cls._lock:
            if cls._inst is None:
                cls._inst = super().__new__(cls)
                cls._inst._init = False
            return cls._inst

    def __init__(self):
        if self._init: return
        with self._lock:
            if self._init: return
            self.keys = []
            i = 1
            while True:
                k = os.getenv(f"MISTRAL_API_KEY_{i}")
                if not k: break
                self.keys.append(k); i += 1
            if not self.keys:
                raise RuntimeError("Export at least one MISTRAL_API_KEY_1 in your .env file")
            self._cycler = cycle(self.keys)
            logger.info("Loaded %d Mistral key(s) for rotation", len(self.keys))
            self._init = True

    def get_key(self) -> str:
        with self._lock:
            key = next(self._cycler)
            logger.debug("Rotated Mistral key: %s…", key[:12])
            return key

# Instantiate them ONCE, here in this file
groq_key_manager = GroqKeyManager()
mistral_key_manager = MistralKeyManager()