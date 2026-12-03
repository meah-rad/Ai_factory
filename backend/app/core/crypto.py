"""字段级加密（AES-256-GCM），用于模型供应商的 API Key。

设计要点
--------
1. **根密钥来自 `SECRET_KEY`**：用 HKDF-SHA256 派生独立的加密密钥，
   避免「同一把密钥既签 JWT 又加密字段」造成用途混叠（泄漏一处即全泄漏）。
   `SECRET_KEY` 轮换会使旧密文无法解密 —— 这是有意的取舍，V1.0 不做密钥版本迁移。
2. **AES-GCM 带认证**：密文被篡改会在解密时抛 `InvalidTag`，不会静默返回垃圾。
3. **不返回明文**：接口只返回 `last4`（`sk-…abcd` 的后 4 位）与 `has_key` 布尔，
   明文只在「调用上游」的瞬间存在于内存。
4. 密文格式 `v1.<base64url(nonce)>.<base64url(ciphertext)>`：前缀留版本位，
   将来换算法可以按 `v1/v2` 分流解密。
"""

from __future__ import annotations

import base64
import secrets

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app.core.config import get_settings

_VERSION = "v1"
_NONCE_BYTES = 12
_HKDF_INFO = b"aif.field-encryption.v1"
_HKDF_SALT = b"aif-software-factory"


class SecretDecryptionError(Exception):
    """密文无法解密（多半是 `SECRET_KEY` 变了）。"""


def _derive_key() -> bytes:
    hkdf = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=_HKDF_SALT,
        info=_HKDF_INFO,
    )
    return hkdf.derive(get_settings().secret_key.encode("utf-8"))


def _b64encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _b64decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(value + padding)


def encrypt_secret(plaintext: str) -> str:
    """加密一段明文（如 API Key），返回可直接入库的字符串。"""
    if not plaintext:
        raise ValueError("不能加密空明文")
    nonce = secrets.token_bytes(_NONCE_BYTES)
    ciphertext = AESGCM(_derive_key()).encrypt(nonce, plaintext.encode("utf-8"), None)
    return f"{_VERSION}.{_b64encode(nonce)}.{_b64encode(ciphertext)}"


def decrypt_secret(token: str) -> str:
    """解密 `encrypt_secret` 的产物；密钥不对或密文被改会抛 `SecretDecryptionError`。"""
    try:
        version, nonce_b64, ciphertext_b64 = token.split(".", 2)
    except ValueError as exc:  # pragma: no cover - 库里只会存合法格式
        raise SecretDecryptionError("密文格式非法") from exc
    if version != _VERSION:
        raise SecretDecryptionError(f"不支持的密文版本：{version}")
    try:
        nonce = _b64decode(nonce_b64)
        ciphertext = _b64decode(ciphertext_b64)
        return AESGCM(_derive_key()).decrypt(nonce, ciphertext, None).decode("utf-8")
    except (InvalidTag, ValueError) as exc:
        raise SecretDecryptionError("密文无法解密（SECRET_KEY 可能已轮换）") from exc


def mask_secret(plaintext: str) -> str:
    """只留尾 4 位，用于出参展示与日志。"""
    plaintext = plaintext.strip()
    if len(plaintext) <= 4:
        return "****"
    return f"****{plaintext[-4:]}"
