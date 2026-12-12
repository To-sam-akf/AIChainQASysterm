"""Isolated idle-read diagnostic. No providers, database, or research execution."""
import argparse
import asyncio
import json
from pathlib import Path
import sys
import tempfile


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--repo', type=Path, required=True)
    parser.add_argument('--seconds', type=float, default=3.2)
    args = parser.parse_args()
    sys.path.insert(0, str(args.repo.resolve()))
    from aika import api_streaming
    from aika.research_protocol import last_seq
    from aika.sse_workers import SSEConfig, SSEWorkerPool
    from tests.support.workspace import query_store

    async def run(directory):
        store, cid, state = query_store(directory)
        capture = store.capture
        captures, heartbeat_times = [], []
        loop = asyncio.get_running_loop()
        begin = loop.time()
        def observed(identity):
            captures.append(loop.time() - begin)
            return capture(identity)
        store.capture = observed
        pool = SSEWorkerPool(SSEConfig())
        stream = api_streaming.conversation_task_events(store, cid, state.task_id,
            last_seq(store.task(cid, state.task_id)), pool=pool)
        async def consume():
            async for frame in stream:
                assert frame.startswith(':'), 'idle replay unexpectedly sent content'
                heartbeat_times.append(loop.time() - begin)
        consumer = asyncio.create_task(consume())
        try:
            await asyncio.sleep(args.seconds)
        finally:
            consumer.cancel()
            await asyncio.gather(consumer, return_exceptions=True)
            await stream.aclose()
            await asyncio.to_thread(pool.close)
        result = {'repo': str(args.repo), 'window_seconds': args.seconds,
            'captures': len(captures), 'capture_times': captures,
            'heartbeats': heartbeat_times, 'pool_after': pool.stats()}
        assert result['pool_after']['connections'] == result['pool_after']['running'] == result['pool_after']['queued'] == 0
        return result

    with tempfile.TemporaryDirectory(prefix='aika-p11-idle-') as directory:
        print(json.dumps(asyncio.run(run(Path(directory))), sort_keys=True))


if __name__ == '__main__':
    main()
