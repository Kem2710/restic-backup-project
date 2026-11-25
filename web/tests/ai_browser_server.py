"""Server chỉ dành cho browser test; không phải tùy chọn provider production."""

import asyncio
import json
import os
from pathlib import Path

from test_ai import FakeProvider

from app.main import create_app


def create():
    app = create_app()

    class BrowserFake(FakeProvider):
        async def generate(self, settings, key, payload):
            root = Path(os.environ["BACKUPWEB_TEST_AI_ROOT"])
            with (root / "calls.jsonl").open("a") as stream:
                stream.write(json.dumps(payload) + "\n")
            self.mode = json.loads((root / "mode.json").read_text())["mode"]
            await asyncio.sleep(1)
            return await super().generate(settings, key, payload)

    app.state.ai_provider = BrowserFake()
    return app
