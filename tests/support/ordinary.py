"""Deterministic tool-free model used only in offline ordinary-chat tests."""
from aika.llm_client import ChatTextResult


class OrdinaryLLM:
    model = "offline-ordinary"
    max_tokens = 128

    def __init__(self, observer=None):
        self.observer = observer
        self.calls = []

    def chat_messages(self, **request):
        self.calls.append(request)
        if self.observer:
            self.observer({"http_status": 200, "usage": {"total_tokens": 20}})
        return ChatTextResult(content="你好，我是 AIKA 的 AI 助手。液冷利用液体传热。", model=self.model,
                              usage={"total_tokens": 20}, finish_reason="stop")


def process_probe(directory):
    """Real signal probe; local fake model and isolated conversation files only."""
    import signal
    import time
    from pathlib import Path
    from aika import ordinary_chat
    from aika.conversation_store import ConversationStore
    from aika.conversation_tasks import ConversationTaskRuntime
    root = Path(directory)
    root.mkdir(exist_ok=True)
    store = ConversationStore(root / "conversations")
    cid = store.create()["id"]
    runtime = ConversationTaskRuntime()
    class Blocking(OrdinaryLLM):
        def chat_messages(self, **kwargs):
            with (root / "calls").open("a") as stream:
                stream.write("model-request\n")
            (root / "entered").touch()
            deadline = time.monotonic() + 15
            while not (root / "release").exists():
                if time.monotonic() >= deadline:
                    raise TimeoutError()
                time.sleep(.01)
            return super().chat_messages(**kwargs)
    ordinary_chat.create_client = lambda observer: Blocking(observer)
    signal.signal(signal.SIGTERM, lambda *_: runtime.shutdown())
    turn = runtime.submit(store, cid, {"question": "你好", "request_id": "signal",
        "thinking_enabled": False, "reasoning_effort": ""}, None, None, None)
    (root / "identity").write_text(cid + "\n" + turn["task_id"])
    while not (root / "release").exists():
        time.sleep(.01)
    runtime.shutdown()


if __name__ == "__main__":
    import sys
    process_probe(sys.argv[1])
