"""
Strictly READ-ONLY Firebase Firestore REST API client for Viraj Enterprises.

SAFETY GUARANTEE:
- Uses ONLY HTTP GET requests via requests.get().
- Contains ZERO write, update, patch, post, or delete operations.
- Cannot modify or delete any client data in Firebase.
"""

from typing import Any, Dict, List
import requests
import streamlit as st

PROJECT_ID = "viraj-enterprises-pos"
BASE_URL = f"https://firestore.googleapis.com/v1/projects/{PROJECT_ID}/databases/(default)/documents"


def _decode_firestore_value(val: Dict[str, Any]) -> Any:
    """Recursively decode a Firestore REST API typed value into native Python types."""
    if not isinstance(val, dict):
        return val
    if "stringValue" in val:
        return val["stringValue"]
    if "integerValue" in val:
        try:
            return int(val["integerValue"])
        except (ValueError, TypeError):
            return 0
    if "doubleValue" in val:
        try:
            return float(val["doubleValue"])
        except (ValueError, TypeError):
            return 0.0
    if "booleanValue" in val:
        return bool(val["booleanValue"])
    if "nullValue" in val:
        return None
    if "timestampValue" in val:
        return val["timestampValue"]
    if "arrayValue" in val:
        values = val["arrayValue"].get("values", [])
        return [_decode_firestore_value(v) for v in values]
    if "mapValue" in val:
        fields = val["mapValue"].get("fields", {})
        return {k: _decode_firestore_value(v) for k, v in fields.items()}
    return None


def _decode_document(doc: Dict[str, Any]) -> Dict[str, Any]:
    """Decode a single Firestore document into a flat Python dictionary."""
    fields = doc.get("fields", {})
    decoded = {k: _decode_firestore_value(v) for k, v in fields.items()}
    doc_name = doc.get("name", "")
    doc_id = doc_name.rsplit("/", 1)[-1] if doc_name else ""
    if doc_id and not decoded.get("id"):
        decoded["id"] = doc_id
    decoded["_doc_id"] = doc_id
    return decoded


def fetch_collection_readonly(collection_name: str, page_size: int = 300) -> List[Dict[str, Any]]:
    """
    Fetch all documents from a Firestore collection using strictly HTTP GET requests.
    Handles pagination automatically via nextPageToken.
    """
    docs: List[Dict[str, Any]] = []
    next_page_token = None

    while True:
        params = {"pageSize": page_size}
        if next_page_token:
            params["pageToken"] = next_page_token

        # STRICTLY READ-ONLY HTTP GET
        resp = requests.get(f"{BASE_URL}/{collection_name}", params=params, timeout=20)
        resp.raise_for_status()
        payload = resp.json()

        for raw_doc in payload.get("documents", []):
            docs.append(_decode_document(raw_doc))

        next_page_token = payload.get("nextPageToken")
        if not next_page_token:
            break

    return docs


@st.cache_data(ttl=300, show_spinner=False)
def load_all_live_data() -> Dict[str, List[Dict[str, Any]]]:
    """Load all Viraj Enterprises collections in read-only mode (cached for 5 minutes)."""
    collections = ["items", "invoices", "customers", "expenses", "salesmen", "settings"]
    result: Dict[str, List[Dict[str, Any]]] = {}

    for col in collections:
        try:
            result[col] = fetch_collection_readonly(col)
        except Exception as exc:
            result[col] = []
            result[f"_error_{col}"] = [str(exc)]

    return result
