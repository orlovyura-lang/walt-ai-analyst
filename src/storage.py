"""Authenticated encrypted state in a separate branch, persisted before delivery."""
import base64
import hashlib
from datetime import datetime,timezone
import json
import os
from pathlib import Path
import subprocess
from cryptography.hazmat.primitives.ciphers.aead import AESGCM


class Store:
    def __init__(self, path, key, legacy_token=None):
        self.path = Path(path)
        if key.startswith("pass:") and len(key[5:])>=40:
            raw = hashlib.sha256(key[5:].encode()).digest()
        else:
            raw = base64.b64decode(key,validate=True)
        if len(raw)!=32:
            raise ValueError("STATE_ENCRYPTION_KEY должен кодировать 32 байта")
        self.cipher = AESGCM(raw)
        self.data = {}
        self.migrated = False
        if self.path.exists():
            blob = self.path.read_bytes()
            if blob.startswith(b"WPA2"):
                clear = self.cipher.decrypt(blob[4:16],blob[16:],b"state-v2")
            else:
                old_key = hashlib.sha256(b"Walt paper state v1\0"+legacy_token.encode()).digest()
                clear = AESGCM(old_key).decrypt(blob[:12],blob[12:],b"state-v1")
                self.migrated = True
            self.data = json.loads(clear)

    def save(self):
        nonce = os.urandom(12)
        paths=[self.path.name]
        # Archive and checkpoint enter the same git commit. The live journal stays small.
        for event in self.data.pop("_experiment_log",[]):
            month=datetime.fromtimestamp(event["time"],timezone.utc).strftime("%Y-%m")
            name=f"experiments-{month}.enc"
            iv=os.urandom(12)
            line=iv+self.cipher.encrypt(iv,json.dumps(event).encode(),name.encode())
            with (self.path.parent/name).open("ab") as archive:
                archive.write(base64.b64encode(line)+b"\n")
            if name not in paths:
                paths.append(name)
        self.path.write_bytes(b"WPA2"+nonce+self.cipher.encrypt(nonce,json.dumps(self.data).encode(),b"state-v2"))
        for args in (["add",*paths],["commit","-qm","Checkpoint"],["push","origin","HEAD:paper-state"]):
            subprocess.run(["git",*args],cwd=self.path.parent,check=True)
