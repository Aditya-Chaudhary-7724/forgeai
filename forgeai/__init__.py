"""ForgeAI: brief + documents -> tested, self-improving RAG agent."""

import os

# faiss and torch each ship an OpenMP runtime; on macOS/arm64, importing faiss
# before torch segfaults (exit 139) once both run multi-threaded. Pinning OpenMP
# to one thread avoids it at negligible cost for our corpus sizes.
# See docs/ai-usage.md (bug #1).
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")

__version__ = "0.1.0"
