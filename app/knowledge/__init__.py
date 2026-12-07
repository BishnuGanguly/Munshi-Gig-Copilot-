"""Munshi's knowledge base: retrieval-augmented answers to riders' general questions (schemes, safety, how
to use Munshi), kept apart from their money. Money questions never come here; they are computed in SQL.

Pipeline: documents (content/*.md) -> validate -> chunk -> index (SQLite FTS5, optional embeddings)
-> hybrid retrieval with rank fusion -> relevance gate -> grounded answer with citations -> checks -> trace.
See docs/design/knowledge-rag.md.
"""
from .service import KnowledgeAnswer, KnowledgeService, enabled, get_service, reset

__all__ = ["KnowledgeAnswer", "KnowledgeService", "enabled", "get_service", "reset"]
