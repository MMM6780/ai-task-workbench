"""密钥保险库：AES-256-GCM 加密落盘 + Windows DPAPI 包裹主密钥。

安全边界：
- 每条 API Key 用 AES-256-GCM 加密后存入 SQLite 的 api_keys.ciphertext，明文不落盘。
- 主密钥存 data_dir/master.key：Windows 上用当前账户 DPAPI 包裹（免设主密码），
  其他平台退化为受限权限的原始密钥文件（仅适合本机开发/测试）。
- 界面只展示 hint（尾 4 位脱敏），解密只在发起请求瞬间进行。
"""
from __future__ import annotations

import base64
import os
import sys
import threading
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

_PREFIX = "encv1:"

if sys.platform == "win32":  # pragma: no cover - 平台分支
    import ctypes
    from ctypes import wintypes

    class _Blob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_byte))]

    _crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    _crypt32.CryptProtectData.argtypes = [
        ctypes.POINTER(_Blob), ctypes.c_wchar_p, ctypes.POINTER(_Blob),
        ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_Blob),
    ]
    _crypt32.CryptProtectData.restype = wintypes.BOOL
    _crypt32.CryptUnprotectData.argtypes = [
        ctypes.POINTER(_Blob), ctypes.c_void_p, ctypes.POINTER(_Blob),
        ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_Blob),
    ]
    _crypt32.CryptUnprotectData.restype = wintypes.BOOL
    _kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    _kernel32.LocalFree.restype = ctypes.c_void_p

    def _to_blob(data: bytes):
        buf = ctypes.create_string_buffer(data, len(data))
        blob = _Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_byte)))
        return blob, buf

    def _dpapi_protect(data: bytes) -> bytes | None:
        try:
            src, _buf = _to_blob(data)
            out = _Blob()
            if not _crypt32.CryptProtectData(ctypes.byref(src), "ai-task-workbench", None, None, None, 0, ctypes.byref(out)):
                return None
            try:
                return ctypes.string_at(out.pbData, out.cbData)
            finally:
                _kernel32.LocalFree(out.pbData)
        except Exception:
            return None

    def _dpapi_unprotect(data: bytes) -> bytes | None:
        try:
            src, _buf = _to_blob(data)
            out = _Blob()
            if not _crypt32.CryptUnprotectData(ctypes.byref(src), None, None, None, None, 0, ctypes.byref(out)):
                return None
            try:
                return ctypes.string_at(out.pbData, out.cbData)
            finally:
                _kernel32.LocalFree(out.pbData)
        except Exception:
            return None
else:  # pragma: no cover

    def _dpapi_protect(data: bytes) -> bytes | None:
        return None

    def _dpapi_unprotect(data: bytes) -> bytes | None:
        return None


class Vault:
    """加解密与主密钥管理。"""

    def __init__(self, key_path: str | Path):
        self.key_path = Path(key_path)
        self._key: bytes | None = None
        self.key_protected = False
        # 并发执行时多个子任务线程可能同时首次取密钥，加锁避免重复生成主密钥
        self._lock = threading.RLock()

    def _load_or_create_key(self) -> bytes:
        if self._key is not None:
            return self._key
        with self._lock:
            if self._key is not None:
                return self._key
            self.key_path.parent.mkdir(parents=True, exist_ok=True)
            if self.key_path.exists():
                raw = self.key_path.read_bytes()
                if raw.startswith(b"dpapi:"):
                    plain = _dpapi_unprotect(base64.b64decode(raw[6:]))
                    if not plain:
                        raise RuntimeError("主密钥解封失败：当前系统账户无法解开 DPAPI 保护的主密钥")
                    self._key = plain
                    self.key_protected = True
                else:
                    self._key = base64.b64decode(raw)
            else:
                key = os.urandom(32)
                self._write_key(key)
                self._key = key
            return self._key

    def _write_key(self, key: bytes) -> None:
        protected = _dpapi_protect(key)
        if protected:
            self.key_path.write_bytes(b"dpapi:" + base64.b64encode(protected))
            self.key_protected = True
        else:
            self.key_path.write_bytes(base64.b64encode(key))
            self.key_protected = False
        try:
            os.chmod(self.key_path, 0o600)
        except OSError:
            pass

    @staticmethod
    def _encrypt_with(key: bytes, plaintext: str) -> str:
        nonce = os.urandom(12)
        ct = AESGCM(key).encrypt(nonce, plaintext.encode("utf-8"), None)
        return _PREFIX + base64.b64encode(nonce + ct).decode("ascii")

    def encrypt(self, plaintext: str) -> str:
        key = self._load_or_create_key()
        return self._encrypt_with(key, plaintext)

    def decrypt(self, token: str) -> str:
        if not token or not token.startswith(_PREFIX):
            raise ValueError("不支持的密文格式")
        raw = base64.b64decode(token[len(_PREFIX):])
        key = self._load_or_create_key()
        return AESGCM(key).decrypt(raw[:12], raw[12:], None).decode("utf-8")

    def rotate_master_key(self, ciphertexts: list[str]) -> list[str]:
        """生成新主密钥，并用它重新加密全部给定密文；返回新密文列表（顺序一致）。

        先解密全部旧密文、生成新密钥、写出密钥文件成功后再切换内存密钥；
        任何一步失败都保留旧密钥与旧密文不变。
        """
        with self._lock:
            self._load_or_create_key()
            plains = [self.decrypt(token) for token in ciphertexts]
            new_key = os.urandom(32)
            new_tokens = [self._encrypt_with(new_key, p) for p in plains]
            self._write_key(new_key)
            self._key = new_key
            return new_tokens
