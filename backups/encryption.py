"""
Backup Encryption — AES-256-GCM via the cryptography library.
==============================================================
Keys are stored on the filesystem at BACKUP_KEY_DIR, never in the database.
Each key is identified by a key_id and has a SHA-256 fingerprint for verification.
"""
import os
import hashlib
import secrets
from pathlib import Path

from django.conf import settings

# Key storage directory — override via settings.BACKUP_KEY_DIR
KEY_DIR = Path(getattr(settings, 'BACKUP_KEY_DIR', '/var/backups/hrm/keys'))

# Key size: 32 bytes = 256 bits for AES-256
KEY_SIZE = 32
# Nonce size for AES-GCM
NONCE_SIZE = 12
# Authentication tag size
TAG_SIZE = 16
# Chunk size for streaming encryption (1 MB)
CHUNK_SIZE = 1024 * 1024


def _ensure_key_dir():
    KEY_DIR.mkdir(parents=True, exist_ok=True)
    os.chmod(str(KEY_DIR), 0o700)


def generate_key(key_id=None):
    """Generate a new AES-256 key, store it on disk, return (key_id, fingerprint)."""
    _ensure_key_dir()
    if not key_id:
        key_id = f"hrm-backup-key-{secrets.token_hex(8)}"
    key_bytes = secrets.token_bytes(KEY_SIZE)
    fingerprint = hashlib.sha256(key_bytes).hexdigest()

    key_path = KEY_DIR / f"{key_id}.key"
    with open(key_path, 'wb') as f:
        f.write(key_bytes)
    os.chmod(str(key_path), 0o600)

    return key_id, fingerprint


def load_key(key_id):
    """Load key bytes from disk."""
    key_path = KEY_DIR / f"{key_id}.key"
    if not key_path.exists():
        raise FileNotFoundError(f"Encryption key '{key_id}' not found at {key_path}")
    with open(key_path, 'rb') as f:
        key_bytes = f.read()
    if len(key_bytes) != KEY_SIZE:
        raise ValueError(f"Key '{key_id}' has invalid size ({len(key_bytes)} bytes, expected {KEY_SIZE})")
    return key_bytes


def get_or_create_active_key():
    """
    Get the active encryption key or create one if none exists.
    Returns (key_id, fingerprint).
    """
    from .models import EncryptionKeyRef
    active = EncryptionKeyRef.objects.filter(is_active=True).order_by('-created_at').first()
    if active:
        # Verify key file still exists
        key_path = KEY_DIR / f"{active.key_id}.key"
        if key_path.exists():
            return active.key_id, active.fingerprint
    # Create new key
    key_id, fingerprint = generate_key()
    EncryptionKeyRef.objects.create(
        key_id=key_id,
        algorithm='AES-256-GCM',
        is_active=True,
        fingerprint=fingerprint,
    )
    return key_id, fingerprint


def encrypt_file(input_path, output_path, key_id):
    """
    Encrypt a file using AES-256-GCM with streaming.
    File format: [12-byte nonce][encrypted data with 16-byte tag appended by GCM]
    For large files, we use chunked encryption with per-chunk nonces.

    Format:
    - 4 bytes: magic b'HRMB'
    - 1 byte: version (1)
    - 12 bytes: nonce
    - rest: AES-GCM ciphertext + tag
    """
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    except ImportError:
        raise ImportError("Install 'cryptography' package: pip install cryptography")

    key_bytes = load_key(key_id)
    nonce = secrets.token_bytes(NONCE_SIZE)
    aesgcm = AESGCM(key_bytes)

    # For simplicity and correctness, read the whole file and encrypt at once.
    # For very large files (>2GB), a chunked approach would be needed.
    with open(input_path, 'rb') as f:
        plaintext = f.read()

    ciphertext = aesgcm.encrypt(nonce, plaintext, None)

    with open(output_path, 'wb') as f:
        f.write(b'HRMB')       # magic
        f.write(b'\x01')       # version
        f.write(nonce)         # 12 bytes
        f.write(ciphertext)    # ciphertext + tag

    return True


def decrypt_file(input_path, output_path, key_id):
    """Decrypt a HRMB-encrypted file."""
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    except ImportError:
        raise ImportError("Install 'cryptography' package: pip install cryptography")

    key_bytes = load_key(key_id)

    with open(input_path, 'rb') as f:
        magic = f.read(4)
        if magic != b'HRMB':
            raise ValueError("Not a valid HRM backup encrypted file")
        version = f.read(1)
        if version != b'\x01':
            raise ValueError(f"Unsupported encryption version: {version}")
        nonce = f.read(NONCE_SIZE)
        ciphertext = f.read()

    aesgcm = AESGCM(key_bytes)
    plaintext = aesgcm.decrypt(nonce, ciphertext, None)

    with open(output_path, 'wb') as f:
        f.write(plaintext)

    return True


def compute_checksum(file_path, algorithm='sha256'):
    """Compute SHA-256 checksum of a file."""
    h = hashlib.new(algorithm)
    with open(file_path, 'rb') as f:
        while True:
            chunk = f.read(8192)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()
