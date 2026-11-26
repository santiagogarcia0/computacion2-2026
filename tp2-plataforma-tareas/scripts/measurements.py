"""Reproduce the three measurements required by the TP2 assignment."""

import argparse
import asyncio
import time

import aiohttp


FINAL_STATES = {"completada", "fallida", "cancelada"}
REQUEST_TIMEOUT = aiohttp.ClientTimeout(total=180)


async def submit_task(session, base_url, task_type, payload, timeout=120):
    async with session.post(
        f"{base_url}/tareas",
        json={
            "type": task_type,
            "payload": payload,
            "timeout": timeout,
        },
    ) as response:
        response.raise_for_status()
        return (await response.json())["id"]


async def wait_for_task(session, base_url, task_id, poll_interval):
    while True:
        async with session.get(f"{base_url}/tareas/{task_id}") as response:
            response.raise_for_status()
            task = await response.json()

        if task["status"] in FINAL_STATES:
            if task["status"] != "completada":
                raise RuntimeError(
                    f"La tarea {task_id} terminó como {task['status']}: "
                    f"{task.get('error')}"
                )
            return task

        await asyncio.sleep(poll_interval)


def ensure_downloads_succeeded(task):
    errors = [
        result["error"]
        for result in task["result"]
        if "error" in result
    ]
    if errors:
        raise RuntimeError(f"Fallaron descargas: {errors}")


async def measure_io(session, base_url, urls, poll_interval):
    sequential_start = time.perf_counter()
    for url in urls:
        task_id = await submit_task(
            session,
            base_url,
            "descargar",
            {"urls": [url]},
        )
        task = await wait_for_task(
            session,
            base_url,
            task_id,
            poll_interval,
        )
        ensure_downloads_succeeded(task)
    sequential_seconds = time.perf_counter() - sequential_start

    concurrent_start = time.perf_counter()
    task_id = await submit_task(
        session,
        base_url,
        "descargar",
        {"urls": urls},
    )
    task = await wait_for_task(
        session,
        base_url,
        task_id,
        poll_interval,
    )
    ensure_downloads_succeeded(task)
    concurrent_seconds = time.perf_counter() - concurrent_start

    print("\nMedición 1 — descargas ejecutadas por la API")
    print(f"20 tareas de una URL (secuencial): {sequential_seconds:.3f} s")
    print(f"1 tarea con 20 URLs concurrentes: {concurrent_seconds:.3f} s")
    print(
        "Speedup: "
        f"{sequential_seconds / concurrent_seconds:.2f}x"
    )


async def post_and_discard(session, url):
    async with session.post(url) as response:
        response.raise_for_status()
        await response.read()


async def measure_event_loop(session, base_url):
    async def measure_endpoint(path):
        endpoint_start = time.perf_counter()
        request = asyncio.create_task(
            post_and_discard(session, f"{base_url}{path}")
        )
        await asyncio.sleep(0.1)

        get_start = time.perf_counter()
        async with session.get(f"{base_url}/tareas") as response:
            response.raise_for_status()
            await response.read()
        get_seconds = time.perf_counter() - get_start
        await request
        endpoint_seconds = time.perf_counter() - endpoint_start
        return endpoint_seconds, get_seconds

    blocked_total, blocked_get = await measure_endpoint("/prueba-bloqueo")
    executor_total, executor_get = await measure_endpoint("/prueba-executor")

    print("\nMedición 2 — latencia de GET /tareas durante el hash")
    print(
        f"Sin executor: POST {blocked_total:.3f} s; "
        f"GET {blocked_get:.3f} s"
    )
    print(
        f"Con asyncio.to_thread: POST {executor_total:.3f} s; "
        f"GET {executor_get:.3f} s"
    )


async def measure_pool(session, base_url, counts, seconds, poll_interval):
    print("\nMedición 3 — techo del pool")
    print(f"Duración por tarea: {seconds} s")
    for count in counts:
        start = time.perf_counter()
        task_ids = await asyncio.gather(
            *(
                submit_task(
                    session,
                    base_url,
                    "esperar",
                    {"seconds": seconds},
                    timeout=seconds * 4,
                )
                for _ in range(count)
            )
        )
        await asyncio.gather(
            *(
                wait_for_task(session, base_url, task_id, poll_interval)
                for task_id in task_ids
            )
        )
        print(f"{count:>3} tareas: {time.perf_counter() - start:.3f} s")


async def run(args):
    async with aiohttp.ClientSession(timeout=REQUEST_TIMEOUT) as session:
        if args.measurement in {"io", "all"}:
            urls = args.url or ["https://example.com"]
            urls = (urls * (20 // len(urls) + 1))[:20]
            await measure_io(
                session,
                args.base_url,
                urls,
                args.poll_interval,
            )

        if args.measurement in {"event-loop", "all"}:
            await measure_event_loop(session, args.base_url)

        if args.measurement in {"pool", "all"}:
            await measure_pool(
                session,
                args.base_url,
                args.pool_counts,
                args.pool_seconds,
                args.poll_interval,
            )


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--base-url",
        default="http://127.0.0.1:8000",
        help="Base URL of the running TP2 API",
    )
    parser.add_argument(
        "--measurement",
        choices=("io", "event-loop", "pool", "all"),
        default="all",
    )
    parser.add_argument(
        "--url",
        action="append",
        help="URL to download; repeat to use several URLs (20 are measured)",
    )
    parser.add_argument(
        "--pool-counts",
        default="4,8,16,32",
        help="Comma-separated task counts for the pool measurement",
    )
    parser.add_argument("--pool-seconds", type=int, default=10)
    parser.add_argument("--poll-interval", type=float, default=0.2)
    args = parser.parse_args()
    args.pool_counts = [
        int(count.strip()) for count in args.pool_counts.split(",")
    ]
    args.base_url = args.base_url.rstrip("/")
    return args


if __name__ == "__main__":
    asyncio.run(run(parse_args()))
