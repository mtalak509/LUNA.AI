"""RAG services bound to the current turn and inherited by delegated tasks."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass

from langchain_core.tools import ToolException
from qdrant_client import AsyncQdrantClient

from core.config import InfraConfig
from core.services.embedding_service import EmbeddingService
from core.services.qdrant_service import QdrantService
from core.services.rag_service import RAGService


@dataclass(frozen=True)
class Clients:
    """Набор процессных зависимостей, видимых тулам через `get_clients()`.

    `rag` = `None`, когда подсистема RAG отключена флагом (`RAG_ENABLED=false`): клиенты не
    строятся, а RAG-тулы вычтены из пула (`assemble_pool`), поэтому `get_clients().rag` в этом
    режиме никто не дёргает. Проводка (импорты сервисов, ветка сборки) сохранена.
    """

    rag: RAGService | None = None

_clients: ContextVar[Clients | None] = ContextVar("clients", default=None)


def set_clients(value: Clients) -> None:
    """Bind an explicit dependency in the current execution context."""
    _clients.set(value)


@contextmanager
def bind_clients(value: Clients) -> Iterator[None]:
    token = _clients.set(value)
    try:
        yield
    finally:
        _clients.reset(token)


def get_clients() -> Clients:
    value = _clients.get()
    if value is None:
        raise ToolException(
            "Клиенты не инициализированы: set_clients(...) не был вызван на старте процесса"
        )
    return value


def from_config(config: InfraConfig) -> Clients:
    """Собрать `Clients` из `InfraConfig` голыми конструкторами (как в lifespan).

      Узкий helper для дев-входов. Полноценный жизненный цикл клиентов (lazy `httpx`,
      `aclose` в shutdown) проводится в прод-`lifespan` — здесь минимум для обкатки.

      RAG отключён (`RAG_ENABLED=false`) → embedding/qdrant/rag НЕ строим, отдаём пустой холдер.
      """
    if not config.rag_enabled:
        return Clients(rag=None)

    # Embedding-эндпоинт живёт на СВОЁМ сервере с СВОИМ ключом (не GPUSTACK_*).
    embeddings = EmbeddingService(
        base_url=config.embedding.base_url,
        model=config.embedding.model,
        api_key=config.embedding.api_key or None,
        timeout_s=config.http.timeout_s,
        retries=config.http.retries,
        backoff_base_s=config.http.backoff_base_s,
    )

    scheme = "https" if config.qdrant.use_ssl else "http"
    qdrant = QdrantService(
        AsyncQdrantClient(
            url=f"{scheme}://{config.qdrant.host}:{config.qdrant.port}",
            prefix=config.qdrant.prefix or None,
            check_compatibility=False,
        )
    )

    rag = RAGService(embeddings, qdrant)

    return Clients(rag=rag)