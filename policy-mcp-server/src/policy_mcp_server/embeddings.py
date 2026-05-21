from openai import AzureOpenAI, OpenAI

from policy_mcp_server.config import Settings


class EmbeddingClient:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        if settings.azure_openai_endpoint:
            self.client = AzureOpenAI(
                api_key=settings.embedding_api_key,
                azure_endpoint=settings.embedding_base_url,
                api_version=settings.openai_api_version,
            )
        else:
            self.client = OpenAI(
                api_key=settings.embedding_api_key,
                base_url=settings.embedding_base_url,
            )

    def embed_query(self, query: str) -> list[float]:
        response = self.client.embeddings.create(
            model=self.settings.embeddings_model,
            input=query,
        )
        return list(response.data[0].embedding)

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        response = self.client.embeddings.create(
            model=self.settings.embeddings_model,
            input=texts,
        )
        return [list(item.embedding) for item in response.data]
