"""
FlowMind AI - Chunk Field Access Utility
Unified helper functions for safe field access across both object (Chunk, RetrievedChunk, EvidenceCitation)
and dict representations of retrieved chunks and citations.
"""
from typing import Any, Dict, Optional, Union

def get_chunk_field(chunk: Any, field: str, default: Any = None) -> Any:
    """
    Safely access a field from either a dict or an object.
    Checks direct dict key first, then object attribute, then metadata dict.
    """
    if chunk is None:
        return default
    if isinstance(chunk, dict):
        if field in chunk and chunk[field] is not None:
            return chunk[field]
        meta = chunk.get("metadata")
        if isinstance(meta, dict) and field in meta and meta[field] is not None:
            return meta[field]
        return default

    # Object access
    if hasattr(chunk, field):
        val = getattr(chunk, field)
        if val is not None:
            return val
    meta = getattr(chunk, "metadata", None)
    if isinstance(meta, dict) and field in meta and meta[field] is not None:
        return meta[field]
    return default

def get_source_id(chunk: Any) -> str:
    """Extract source_id from chunk (dict or object)."""
    val = get_chunk_field(chunk, "source_id")
    if val is not None and str(val).strip():
        return str(val).strip()
    cid = get_chunk_field(chunk, "chunk_id") or get_chunk_field(chunk, "id")
    if cid and "#" in str(cid):
        return str(cid).split("#")[0].strip()
    return ""

def get_chunk_index(chunk: Any) -> int:
    """Extract chunk_index as an int from chunk (dict or object)."""
    val = get_chunk_field(chunk, "chunk_index")
    if val is not None:
        try:
            return int(val)
        except (ValueError, TypeError):
            pass
    cid = get_chunk_field(chunk, "chunk_id") or get_chunk_field(chunk, "id")
    if cid and "#chunk_" in str(cid):
        try:
            return int(str(cid).split("#chunk_")[1])
        except (ValueError, TypeError):
            pass
    return 0

def get_chunk_content(chunk: Any) -> str:
    """Extract chunk text/content from chunk (dict or object)."""
    content = get_chunk_field(chunk, "content")
    if content is not None:
        return str(content)
    text = get_chunk_field(chunk, "text")
    if text is not None:
        return str(text)
    return ""

def get_source_type(chunk: Any) -> str:
    """Extract source_type ('ticket', 'policy', etc.) from chunk (dict or object)."""
    st = get_chunk_field(chunk, "source_type")
    if st is not None and str(st).strip():
        return str(st).strip()
    sid = get_source_id(chunk)
    if sid.startswith("TKT-"):
        return "ticket"
    if sid.endswith(".md"):
        return "policy"
    return "unknown"

def format_chunk_id(chunk: Any) -> str:
    """Format canonical chunk id: '{source_id}#chunk_{chunk_index}'."""
    cid = get_chunk_field(chunk, "chunk_id") or get_chunk_field(chunk, "id")
    if cid and "#chunk_" in str(cid):
        return str(cid).strip()
    sid = get_source_id(chunk)
    idx = get_chunk_index(chunk)
    return f"{sid}#chunk_{idx}"

def chunk_to_repr(chunk: Any) -> Dict[str, Any]:
    """Convert chunk to standard representation dict: {'id': ..., 'text': ...}."""
    return {
        "id": format_chunk_id(chunk),
        "text": get_chunk_content(chunk)
    }

def chunk_to_dict(chunk: Any) -> Dict[str, Any]:
    """Convert chunk to standard full dict."""
    return {
        "id": format_chunk_id(chunk),
        "chunk_id": format_chunk_id(chunk),
        "source_id": get_source_id(chunk),
        "chunk_index": get_chunk_index(chunk),
        "source_type": get_source_type(chunk),
        "content": get_chunk_content(chunk),
        "text": get_chunk_content(chunk),
    }
