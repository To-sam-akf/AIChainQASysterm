"""Deprecated import compatibility for the unimplemented AIKA Core adapter."""

from __future__ import annotations

import warnings
from typing import Any

from aika.aika_core.models import ClaimRecord, CompanyProfile, EvidenceCard, GraphEdge, ResearchBackend


_UNIMPLEMENTED_MESSAGE = (
    "PostgresResearchBackend is deprecated and unimplemented; "
    "use CSVResearchBackend or SQLiteResearchBackend for AIKA Core."
)


class PostgresResearchBackend(ResearchBackend):
    """Deprecated, unimplemented compatibility stub; never opens a database.

    The Web service uses PostgresRetrievalStore independently of this class.
    """

    def __init__(self, retrieval_store: Any | None = None) -> None:
        warnings.warn(_UNIMPLEMENTED_MESSAGE, DeprecationWarning, stacklevel=2)
        self.retrieval_store = retrieval_store

    def search_evidence(self, query: str, *, top_k: int = 8, **filters: Any) -> list[EvidenceCard]:
        raise NotImplementedError(_UNIMPLEMENTED_MESSAGE)

    def search_claims(self, query: str, *, top_k: int = 8, **filters: Any) -> list[ClaimRecord]:
        raise NotImplementedError(_UNIMPLEMENTED_MESSAGE)

    def query_graph(
        self,
        *,
        company: str = "",
        technology: str = "",
        relation_type: str = "",
        limit: int = 80,
    ) -> list[GraphEdge]:
        raise NotImplementedError(_UNIMPLEMENTED_MESSAGE)

    def get_company_profile(self, company: str, *, topic: str = "") -> CompanyProfile:
        raise NotImplementedError(_UNIMPLEMENTED_MESSAGE)
