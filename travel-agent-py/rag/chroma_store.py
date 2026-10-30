"""Optional, local-only vector RAG; inference runs in a cancellable subprocess."""
import asyncio
import importlib.util
import json
import os
from pathlib import Path
import sys
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]


class TravelRAGStore:
    COLLECTIONS = {'spots': '景点攻略', 'food': '美食推荐', 'traffic': '交通指南', 'tips': '旅行贴士'}

    def __init__(self, persist_path=None):
        self.persist_path = Path(persist_path or ROOT / 'rag' / 'chroma_db')
        self.model_path = Path(os.getenv('AGENT_RAG_MODEL_PATH', str(ROOT / '.cache' / 'embedding-model')))
        self._client = self._embedder = None

    def get_stats(self):
        enabled = os.getenv('AGENT_RAG_ENABLED', '').lower() == 'true'
        model_cached = (self.model_path / 'modules.json').is_file()
        index_present = (self.persist_path / 'chroma.sqlite3').is_file()
        dependencies = all(importlib.util.find_spec(name) is not None for name in ['chromadb', 'sentence_transformers'])
        return {'status': 'unverified' if enabled and model_cached and index_present and dependencies else 'degraded',
                'enabled': enabled, 'model': 'cached_unverified' if model_cached else 'missing',
                'index': 'present_unverified' if index_present else 'missing',
                'dependencies': 'available' if dependencies else 'missing',
                'source': '本地参考资料，非实时'}

    def _load(self):
        if self._client is not None:
            return
        from chromadb import PersistentClient
        from chromadb.config import Settings
        from sentence_transformers import SentenceTransformer
        self._embedder = SentenceTransformer(str(self.model_path), local_files_only=True, cache_folder=str(ROOT / '.cache' / 'huggingface'))
        self._client = PersistentClient(path=str(self.persist_path), settings=Settings(anonymized_telemetry=False))

    def search(self, query, n_results=3, collection_name=None):
        stats = self.get_stats()
        if stats['status'] != 'unverified':
            return []
        self._load()
        embedding = self._embedder.encode([query]).tolist()
        results = []
        for name in ([collection_name] if collection_name else self.COLLECTIONS):
            try:
                collection = self._client.get_collection(name)
                count = collection.count()
                if not count:
                    continue
                data = collection.query(query_embeddings=embedding, n_results=min(n_results, count))
                for text in data.get('documents', [[]])[0]:
                    results.append({'text': text, 'collection': name, 'source': '本地参考资料', 'realtime': False})
            except Exception:
                continue
        return results[:n_results]

    async def retrieve(self, query, control, n_results=3):
        control.check()
        if self.get_stats()['status'] != 'unverified':
            return []
        env = dict(os.environ)
        env.update(PYTHONDONTWRITEBYTECODE='1', HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1',
                   HF_HOME=str(ROOT / '.cache' / 'huggingface'), XDG_CACHE_HOME=str(ROOT / '.cache'),
                   TEMP=str(ROOT / '.cache'), TMP=str(ROOT / '.cache'), ANONYMIZED_TELEMETRY='False')
        (ROOT / '.cache').mkdir(exist_ok=True)
        # Synchronous spawn acquires the process handle before cancellation can
        # interrupt; file-backed stdio avoids pipe reader threads on Windows.
        with tempfile.TemporaryFile(dir=ROOT / '.cache') as query_file, tempfile.TemporaryFile(dir=ROOT / '.cache') as result_file:
            query_file.write(query.encode('utf-8'))
            query_file.seek(0)
            process = subprocess.Popen(
                [sys.executable, '-B', '-m', 'rag.chroma_store', str(self.persist_path), str(n_results)],
                cwd=str(ROOT), env=env, stdin=query_file, stdout=result_file, stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            try:
                while process.poll() is None:
                    await control.run(asyncio.sleep(.05))
                control.check()
                if process.returncode:
                    return []
                result_file.seek(0)
                try:
                    return json.load(result_file)
                except (ValueError, UnicodeDecodeError):
                    return []
            finally:
                if process.poll() is None:
                    process.kill()
                process.wait(timeout=2)

    def index_documents(self, collection_name, docs):
        if collection_name not in self.COLLECTIONS:
            raise ValueError('未知知识库分类')
        self._load()
        collection = self._client.get_or_create_collection(collection_name)
        collection.upsert(ids=[d['id'] for d in docs], documents=[d['text'] for d in docs],
                          embeddings=self._embedder.encode([d['text'] for d in docs]).tolist(),
                          metadatas=[{k: str(v) for k, v in d.items() if k != 'text'} for d in docs])
        return len(docs)


rag_store = TravelRAGStore()

if __name__ == '__main__':
    # A child only receives the current query; no chat/user state is persisted.
    result = TravelRAGStore(sys.argv[1]).search(sys.stdin.buffer.read().decode('utf-8'), int(sys.argv[2]))
    sys.stdout.buffer.write(json.dumps(result, ensure_ascii=False).encode('utf-8'))
