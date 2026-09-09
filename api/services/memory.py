"""Memory facade — Pinecone (long-term behavioural memory) + embeddings.

Spec:
  - data_model.md §2 (Pinecone index, namespaces, metadata schema, retention)
  - agent_prompts.md §3 Mode A (online retrieval; filter-first; cosine × weight)
  - domain_templates.md §8 (seed-pattern decay: 1.0 days 0–13, 0.5 days 14–29, 0 day 30+)

Design rules baked in here (do not relax without a doc update):
  1. Pinecone is derivable — Postgres `domain_patterns` is source of truth.
     Every upsert here MUST be preceded by a Postgres write at the call site.
     We do not own that write.
  2. **Filter-first retrieval** — every query filters by `user_id` + at least
     one of {domain, kind, time_bucket} before semantic match. Pure semantic
     retrieval on behavioural data is noisy. Enforced by `query_patterns`.
  3. **No PII in metadata** — only IDs and categorical tags (data_model.md §0
     rule 6). The pattern `body` text is what we embed; we do NOT echo it
     into metadata.
  4. **Two namespaces**: `seed` for shipped seed patterns (user_id = zeros);
     `user:<uuid>` for user-derived rows. Mode A queries both and merges,
     re-ranking by `cosine × weight` so decayed seeds fall behind.

Redis short-term memory is a separate facade; this module is Pinecone only.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any
from uuid import UUID

from ..config import settings

log = logging.getLogger(__name__)

SEED_USER_ID = UUID("00000000-0000-0000-0000-000000000000")
SEED_NAMESPACE = "seed"


# ---------------------------------------------------------------------------
# Seed-pattern decay (domain_templates.md §8 / agent_prompts.md §3 Mode A)
# ---------------------------------------------------------------------------


def seed_weight(onboarded_at: date | datetime, today: date | None = None) -> float:
    """Decay curve for seed patterns relative to onboarding date.

    Day 0–13   → 1.0
    Day 14–29  → 0.5
    Day 30+    → 0.0   (caller should filter out, not just demote)
    """
    if isinstance(onboarded_at, datetime):
        onboarded_at = onboarded_at.date()
    today = today or date.today()
    days = (today - onboarded_at).days
    if days < 0:
        return 1.0
    if days < 14:
        return 1.0
    if days < 30:
        return 0.5
    return 0.0


# ---------------------------------------------------------------------------
# Pinecone client (lazy)
# ---------------------------------------------------------------------------

_index = None  # cached pinecone Index handle
_embed_client = None


def _get_index():
    """Return the configured Pinecone Index handle, or None if not configured.

    Mode A retrieval must degrade gracefully when Pinecone is unreachable —
    the planner's filter-first query then falls back to Postgres-only
    pattern lookup. We log and return None rather than raising.
    """
    global _index
    if _index is not None:
        return _index
    if not settings.pinecone_api_key:
        log.info("memory: PINECONE_API_KEY not set; vector retrieval disabled")
        return None
    try:
        from pinecone import Pinecone
    except ImportError:
        log.warning("memory: pinecone package not installed; vector retrieval disabled")
        return None
    try:
        pc = Pinecone(api_key=settings.pinecone_api_key)
        _index = pc.Index(settings.pinecone_index)
    except Exception as exc:  # noqa: BLE001
        log.warning("memory: Pinecone init failed: %s", exc)
        return None
    return _index


def _get_embedder():
    """Return a callable `embed(text) -> list[float]`, or None if unavailable.

    Uses OpenAI `text-embedding-3-small` (1536 dim) to match `PINECONE_DIM`.
    For Azure OpenAI, embeddings need a separate deployment; we keep the
    public openai endpoint (or GitHub Models inference) as the embedder
    source per project_setup.md.
    """
    global _embed_client
    if _embed_client is not None:
        return _embed_client
    api_key = settings.openai_api_key
    if not api_key:
        log.info("memory: no OPENAI_API_KEY for embeddings; retrieval disabled")
        return None
    try:
        from openai import OpenAI
    except ImportError:
        log.warning("memory: openai package not installed; embeddings disabled")
        return None
    base_url = settings.openai_base_url or None
    client = OpenAI(api_key=api_key, base_url=base_url)
    model = settings.embedding_model

    def _embed(text: str) -> list[float] | None:
        try:
            resp = client.embeddings.create(model=model, input=text)
            return list(resp.data[0].embedding)
        except Exception as exc:  # noqa: BLE001
            log.warning("memory: embedding call failed: %s", exc)
            return None

    _embed_client = _embed
    return _embed_client


def _namespace(user_id: UUID) -> str:
    return SEED_NAMESPACE if user_id == SEED_USER_ID else f"user:{user_id}"


# ---------------------------------------------------------------------------
# Public API — upsert
# ---------------------------------------------------------------------------


def upsert_pattern(
    *,
    pattern_id: UUID,
    user_id: UUID,
    domain: str,
    body: str,
    weight: float = 1.0,
    confidence: float | None = None,
    goal_id: UUID | None = None,
    time_bucket: str | None = None,
    when: date | None = None,
) -> bool:
    """Upsert one pattern row into Pinecone. Returns True on success.

    Caller has already written/updated `domain_patterns` in Postgres. This
    mirrors the row to the vector index. `body` is embedded; it is NOT
    stored as metadata (PII rule).
    """
    idx = _get_index()
    embed = _get_embedder()
    if idx is None or embed is None:
        return False
    vec = embed(body)
    if vec is None:
        return False

    metadata: dict[str, Any] = {
        "user_id": str(user_id),
        "kind": "pattern",
        "domain": domain,
        "weight": float(weight),
        "date": (when or date.today()).isoformat(),
    }
    if goal_id is not None:
        metadata["goal_id"] = str(goal_id)
    if time_bucket is not None:
        metadata["time_bucket"] = time_bucket
    if confidence is not None:
        metadata["confidence"] = float(confidence)

    try:
        idx.upsert(
            vectors=[{"id": str(pattern_id), "values": vec, "metadata": metadata}],
            namespace=_namespace(user_id),
        )
        return True
    except Exception as exc:  # noqa: BLE001
        log.warning("memory: pinecone upsert failed (id=%s): %s", pattern_id, exc)
        return False


def upsert_seed_weight(*, pattern_id: UUID, weight: float) -> bool:
    """Update only the `weight` metadata on an existing seed-pattern vector.

    Called by the nightly Reflection job after recomputing seed decay
    (agent_prompts.md §3). Avoids re-embedding the body.
    """
    idx = _get_index()
    if idx is None:
        return False
    try:
        idx.update(
            id=str(pattern_id),
            set_metadata={"weight": float(weight)},
            namespace=SEED_NAMESPACE,
        )
        return True
    except Exception as exc:  # noqa: BLE001
        log.warning("memory: seed weight update failed (id=%s): %s", pattern_id, exc)
        return False


def delete_pattern(*, pattern_id: UUID, user_id: UUID) -> bool:
    idx = _get_index()
    if idx is None:
        return False
    try:
        idx.delete(ids=[str(pattern_id)], namespace=_namespace(user_id))
        return True
    except Exception as exc:  # noqa: BLE001
        log.warning("memory: pinecone delete failed (id=%s): %s", pattern_id, exc)
        return False


# ---------------------------------------------------------------------------
# Public API — Mode A retrieval
# ---------------------------------------------------------------------------


@dataclass
class PatternHit:
    """One retrieval result. `final_score = cosine * weight`."""

    id: str
    score: float  # final score (cosine × weight)
    cosine: float
    weight: float
    domain: str
    user_id: str
    metadata: dict[str, Any]


def query_patterns(
    *,
    user_id: UUID,
    query_text: str,
    domain: str | None = None,
    kind: str | None = "pattern",
    time_bucket: str | None = None,
    min_confidence: float | None = None,
    top_k: int = 5,
    include_seed: bool = True,
    onboarded_at: date | datetime | None = None,
    today: date | None = None,
) -> list[PatternHit]:
    """Mode A retrieval — filter-first Pinecone query, re-ranked by cosine × weight.

    Per agent_prompts.md §3 Mode A:
      - query MUST filter by user_id + at least one of {domain, kind, time_bucket}
      - top_k=5 default
      - final_score = cosine × weight (seed decay applied at write time, but
        we also filter out seeds with weight==0 here as a safety net)

    Returns merged list from `user:<uid>` and `seed` namespaces, sorted by
    final score desc, length ≤ top_k.
    """
    if not (domain or kind or time_bucket):
        raise ValueError(
            "query_patterns: must provide at least one of domain/kind/time_bucket "
            "(filter-first rule, data_model.md §2.2)"
        )

    idx = _get_index()
    embed = _get_embedder()
    if idx is None or embed is None:
        return []
    qvec = embed(query_text)
    if qvec is None:
        return []

    base_filter: dict[str, Any] = {}
    if domain:
        base_filter["domain"] = domain
    if kind:
        base_filter["kind"] = kind
    if time_bucket:
        base_filter["time_bucket"] = time_bucket
    if min_confidence is not None:
        base_filter["confidence"] = {"$gte": float(min_confidence)}

    hits: list[PatternHit] = []

    # User-derived patterns
    hits.extend(
        _query_namespace(
            idx,
            qvec,
            namespace=_namespace(user_id),
            filter_=base_filter,
            top_k=top_k,
        )
    )

    # Seed patterns — only if onboarded < 30d (decayed weight=0 rows already
    # filtered, but we also short-circuit the network call when irrelevant).
    if include_seed and user_id != SEED_USER_ID:
        seed_w = seed_weight(onboarded_at, today=today) if onboarded_at is not None else 1.0
        if seed_w > 0:
            seed_filter = {**base_filter, "weight": {"$gt": 0.0}}
            hits.extend(
                _query_namespace(
                    idx,
                    qvec,
                    namespace=SEED_NAMESPACE,
                    filter_=seed_filter,
                    top_k=top_k,
                )
            )

    hits.sort(key=lambda h: h.score, reverse=True)
    return hits[:top_k]


def _query_namespace(
    idx,
    qvec: list[float],
    *,
    namespace: str,
    filter_: dict[str, Any],
    top_k: int,
) -> list[PatternHit]:
    try:
        res = idx.query(
            vector=qvec,
            top_k=top_k,
            namespace=namespace,
            include_metadata=True,
            filter=filter_ or None,
        )
    except Exception as exc:  # noqa: BLE001
        log.warning("memory: pinecone query failed (ns=%s): %s", namespace, exc)
        return []

    matches = getattr(res, "matches", None) or res.get("matches", [])  # SDK shape
    out: list[PatternHit] = []
    for m in matches:
        md = getattr(m, "metadata", None) or m.get("metadata", {}) or {}
        cosine = float(getattr(m, "score", None) or m.get("score", 0.0))
        weight = float(md.get("weight", 1.0))
        out.append(
            PatternHit(
                id=str(getattr(m, "id", None) or m.get("id")),
                score=cosine * weight,
                cosine=cosine,
                weight=weight,
                domain=str(md.get("domain", "")),
                user_id=str(md.get("user_id", "")),
                metadata=dict(md),
            )
        )
    return out


# ---------------------------------------------------------------------------
# Bulk seed loader (used by api/seed.py at boot)
# ---------------------------------------------------------------------------


def upsert_seeds(rows: Iterable[dict[str, Any]]) -> int:
    """Bulk upsert seed patterns. Each row must carry id, domain, body.

    Returns count of successfully upserted rows.
    """
    n = 0
    for r in rows:
        ok = upsert_pattern(
            pattern_id=r["id"],
            user_id=SEED_USER_ID,
            domain=r["domain"],
            body=r["body"],
            weight=float(r.get("weight", 1.0)),
            when=r.get("when"),
        )
        if ok:
            n += 1
    return n


__all__ = [
    "SEED_USER_ID",
    "SEED_NAMESPACE",
    "PatternHit",
    "seed_weight",
    "upsert_pattern",
    "upsert_seed_weight",
    "delete_pattern",
    "query_patterns",
    "upsert_seeds",
]
