"""Orchestration helper that injects Markdown knowledge context into agent messages."""

from __future__ import annotations

import re
from dataclasses import dataclass
from uuid import UUID, uuid4

from lothyr_ai.agents.base import AgentAdapter
from lothyr_ai.context.knowledge_store import KnowledgeStore, KnowledgeStoreError
from lothyr_ai.core.agent import AgentMessage, AgentMessageRole

DEFAULT_MAX_SOURCES = 5
DEFAULT_MAX_CONTEXT_CHARS = 2_400

_TOKEN_RE = re.compile(r"[0-9A-Za-zÀ-ÖØ-öø-ÿ_]+")
_STOPWORDS = frozenset(
    {
        "a", "o", "as", "os", "um", "uma", "de", "do", "da", "dos", "das",
        "em", "no", "na", "nos", "nas", "por", "para", "com", "sem", "sobre",
        "que", "qual", "quais", "como", "onde", "quando", "e", "ou", "mas",
        "se", "me", "te", "eu", "ele", "ela", "vos", "eles", "elas",
        "tem", "temos", "esta", "está", "estao", "estão", "foi", "sao", "são",
        "ser", "ter", "resuma", "explique", "mostre", "diga", "fale", "anotado",
        "the", "and", "or", "for", "with", "about", "what", "how", "is", "are",
        "in", "on", "of", "to", "an",
    }
)


def extract_search_terms(raw_query: str) -> list[str]:
    """Extract deduplicated, meaningful search terms from a prompt."""
    tokens = _TOKEN_RE.findall(raw_query)
    if not tokens:
        stripped = raw_query.strip()
        return [stripped] if stripped else []
    filtered = [tok for tok in tokens if len(tok) > 1 and tok.lower() not in _STOPWORDS]
    terms = filtered or tokens
    return list(dict.fromkeys(terms))


def build_fts_query(raw_query: str) -> str:
    """Convert a natural-language prompt into a forgiving FTS5 OR query."""
    unique_terms = extract_search_terms(raw_query)
    if not unique_terms:
        return raw_query.strip()
    if len(unique_terms) == 1:
        return unique_terms[0]
    return " OR ".join(unique_terms)


@dataclass(frozen=True, slots=True)
class ContextSnippet:
    """A single knowledge snippet selected for prompt enrichment."""

    path: str
    title: str
    snippet: str
    score: float | None = None


@dataclass(frozen=True, slots=True)
class EnrichedPrompt:
    """Result of combining a user query with retrieved Markdown context."""

    query: str
    prompt: str
    sources: tuple[ContextSnippet, ...]


def format_context_block(sources: tuple[ContextSnippet, ...]) -> str:
    """Format selected snippets into a compact Markdown context block."""
    if not sources:
        return ""
    lines = ["[Contexto do Vault]"]
    for item in sources:
        lines.append(f"- {item.path} ({item.title}): {item.snippet}")
    return "\n".join(lines)


class ContextOrchestrator:
    """Retrieve relevant notes from KnowledgeStore and build AgentMessages."""

    def __init__(
        self,
        store: KnowledgeStore,
        *,
        max_sources: int = DEFAULT_MAX_SOURCES,
        max_context_chars: int = DEFAULT_MAX_CONTEXT_CHARS,
        auto_sync: bool = True,
    ) -> None:
        if max_sources <= 0:
            raise ValueError("max_sources must be positive")
        if max_context_chars <= 0:
            raise ValueError("max_context_chars must be positive")
        self._store = store
        self._max_sources = max_sources
        self._max_context_chars = max_context_chars
        self._auto_sync = auto_sync

    @property
    def store(self) -> KnowledgeStore:
        """Return the underlying KnowledgeStore."""
        return self._store

    def retrieve(self, query: str) -> tuple[ContextSnippet, ...]:
        """Search the store and return bounded context snippets."""
        needle = query.strip()
        if not needle:
            return ()

        if self._auto_sync:
            try:
                self._store.sync_index()
            except KnowledgeStoreError:
                pass

        raw_snippets: list[ContextSnippet] = []
        try:
            terms = extract_search_terms(needle)
            best_by_path: dict[str, tuple[int, object]] = {}
            for term in terms:
                for hit in self._store.search_fts(term, limit=self._max_sources):
                    prev = best_by_path.get(hit.path)
                    if prev is None:
                        best_by_path[hit.path] = (1, hit)
                    else:
                        count, best_hit = prev
                        chosen = hit if hit.score < best_hit.score else best_hit
                        best_by_path[hit.path] = (count + 1, chosen)
            ranked = sorted(
                best_by_path.values(),
                key=lambda item: (-item[0], item[1].score, item[1].path),
            )[: self._max_sources]
            for _, hit in ranked:
                raw_snippets.append(
                    ContextSnippet(
                        path=hit.path,
                        title=hit.title,
                        snippet=hit.snippet.strip(),
                        score=hit.score,
                    )
                )
        except KnowledgeStoreError:
            for hit in self._store.search_notes(needle, limit=self._max_sources):
                raw_snippets.append(
                    ContextSnippet(
                        path=hit.path,
                        title=hit.title,
                        snippet=hit.snippet.strip(),
                        score=None,
                    )
                )

        selected: list[ContextSnippet] = []
        used_chars = 0
        for item in raw_snippets:
            body = item.snippet
            try:
                doc = self._store.read_note(item.path)
                content = getattr(doc, "content", "").strip()
                if content:
                    body = content
            except KnowledgeStoreError:
                pass

            overhead = len(item.path) + len(item.title) + 8
            remaining = self._max_context_chars - used_chars - overhead
            if remaining <= 0:
                if selected:
                    break
                remaining = max(1, self._max_context_chars - overhead)

            if len(body) > remaining:
                if remaining > 3:
                    body = body[: remaining - 3].rstrip() + "..."
                else:
                    body = body[:remaining]

            enriched_item = ContextSnippet(
                path=item.path,
                title=item.title,
                snippet=body,
                score=item.score,
            )
            entry_len = overhead + len(enriched_item.snippet)
            selected.append(enriched_item)
            used_chars += entry_len
            if used_chars >= self._max_context_chars:
                break
        return tuple(selected)

    def build_context(self, query: str) -> EnrichedPrompt:
        """Build an enriched prompt combining retrieved notes with the query."""
        sources = self.retrieve(query)
        block = format_context_block(sources)
        if not block:
            prompt = query
        else:
            instruction = (
                "As notas abaixo vieram do vault local XDG do usuário "
                "(não do workspace do repositório). Use esse conteúdo "
                "diretamente e não procure esses arquivos no disco."
            )
            prompt = f"{instruction}\n\n{block}\n\n[Pergunta]\n{query}"
        return EnrichedPrompt(query=query, prompt=prompt, sources=sources)

    def build_message(
        self,
        query: str,
        session_id: UUID,
        *,
        role: AgentMessageRole = AgentMessageRole.USER,
    ) -> tuple[AgentMessage, tuple[ContextSnippet, ...]]:
        """Create an AgentMessage carrying the enriched prompt and source metadata."""
        enriched = self.build_context(query)
        metadata: dict[str, object] = {
            "knowledge_sources": [item.path for item in enriched.sources],
        }
        message = AgentMessage(
            message_id=uuid4(),
            session_id=session_id,
            role=role,
            content=enriched.prompt,
            native_metadata=metadata,
        )
        return message, enriched.sources

    async def send_with_context(
        self,
        adapter: AgentAdapter,
        query: str,
        session_id: UUID,
    ) -> tuple[AgentMessage, tuple[ContextSnippet, ...]]:
        """Build an enriched message and dispatch it through an AgentAdapter."""
        message, sources = self.build_message(query, session_id)
        response = await adapter.send_message(message)
        return response, sources
