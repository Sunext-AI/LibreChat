from prometheus_client import Counter, Histogram


rag_embeds_total = Counter("rag_embeds_total", "RAG embedding jobs", ["status"])
rag_query_total = Counter("rag_query_total", "RAG query requests")
rag_query_latency_seconds = Histogram("rag_query_latency_seconds", "RAG query latency in seconds")
rag_jobs_failed_total = Counter("rag_jobs_failed_total", "Failed RAG jobs")

