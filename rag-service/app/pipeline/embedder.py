import asyncio

from openai import APITimeoutError, AsyncAzureOpenAI, RateLimitError
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from app.config import Settings


class AzureEmbedder:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.client = AsyncAzureOpenAI(
            api_key=settings.embedding_api_key,
            azure_endpoint=settings.embedding_endpoint,
            api_version=settings.openai_api_version,
        )
        self.semaphore = asyncio.Semaphore(settings.embedding_concurrency)

    async def embed_query(self, text: str) -> list[float]:
        vectors = await self.embed_texts([text])
        return vectors[0]

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        batches = [
            texts[index : index + self.settings.embedding_batch_size]
            for index in range(0, len(texts), self.settings.embedding_batch_size)
        ]
        vectors: list[list[float]] = []
        for batch in batches:
            vectors.extend(await self._embed_batch(batch))
        return vectors

    @retry(
        retry=retry_if_exception_type((RateLimitError, APITimeoutError)),
        wait=wait_exponential(multiplier=1, min=2, max=30),
        stop=stop_after_attempt(3),
        reraise=True,
    )
    async def _embed_batch(self, texts: list[str]) -> list[list[float]]:
        async with self.semaphore:
            response = await self.client.embeddings.create(
                model=self.settings.embeddings_model,
                input=texts,
            )
        return [item.embedding for item in response.data]

