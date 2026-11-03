# Modern Python Performance Tips
1. Use dataclasses with slots=True to reduce memory overhead and speed up attribute access.
2. In SQLite on Windows, enable PRAGMA journal_mode=WAL for high-concurrency read/write.
3. For small batch vector search (<10,000 items), NumPy vector dot product outperforms bloated vector databases.