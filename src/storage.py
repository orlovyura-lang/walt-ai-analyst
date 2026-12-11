"""Authenticated encrypted state in a separate branch, persisted before delivery."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
from cryptography.hazmat.primitives.ciphers.aead import AESGCM


class Store:
    def __init__(self, path, token):
        self.path = Path(path)
        key = hashlib.sha256(b"Walt paper state v1\0"+token.encode()).digest()
        self.cipher = AESGCM(key)
        self.data = {}
        if self.path.exists():
            blob = self.path.read_bytes()
            self.data = json.loads(self.cipher.decrypt(blob[:12],blob[12:],b"state-v1"))

    def save(self):
        nonce = os.urandom(12)
        self.path.write_bytes(nonce+self.cipher.encrypt(nonce,json.dumps(self.data).encode(),b"state-v1"))
        for args in (["add",self.path.name],["commit","-qm","Checkpoint"],["push","origin","HEAD:paper-state"]):
            subprocess.run(["git",*args],cwd=self.path.parent,check=True)
