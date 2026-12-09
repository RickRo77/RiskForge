"""Small storage abstraction; filesystem backend keeps tests and local development offline."""

import json
from pathlib import Path


class FileStorage:
    def __init__(self, root: str | Path = ".riskforge-data") -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def put_json(self, key: str, value: dict) -> None:
        path = self.root / key
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value), encoding="utf-8")

    def get_json(self, key: str) -> dict:
        return json.loads((self.root / key).read_text(encoding="utf-8"))

