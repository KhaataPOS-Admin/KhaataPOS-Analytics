from __future__ import annotations

from khaata_discovery.classify import is_secret_key

__all__ = ["is_secret_key", "strip_secrets", "mask_pii"]

PII_MASK_KEYS = {"email", "phone", "street", "pincode", "dateofbirth", "lastloginip"}


def strip_secrets(doc: dict, *, enable: bool = True) -> dict:
    if not enable:
        return dict(doc)
    out = {}
    for key, value in doc.items():
        if is_secret_key(str(key)):
            continue
        if isinstance(value, dict):
            out[key] = strip_secrets(value, enable=True)
        else:
            out[key] = value
    return out


def mask_pii(doc: dict, *, enable: bool = True) -> dict:
    if not enable:
        return dict(doc)
    out = {}
    for key, value in doc.items():
        k = str(key).lower().replace("_", "")
        if k in PII_MASK_KEYS and value is not None:
            text = str(value)
            out[key] = f"****{text[-4:]}" if len(text) >= 4 else "****"
        elif isinstance(value, dict):
            out[key] = mask_pii(value, enable=True)
        else:
            out[key] = value
    return out
