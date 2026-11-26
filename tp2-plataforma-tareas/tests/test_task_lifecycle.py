import asyncio
import unittest
from unittest.mock import patch

from fastapi import HTTPException

from app.api.tareas import cancel_task, create_task
from app.core.task_manager import TaskManager, TaskManagerShuttingDownError
from app.core.worker_pool import WorkerPool
from app.models.schemas import TaskCreateRequest
from app.models.task import TaskStatus
from scripts.measurements import ensure_downloads_succeeded


class TaskManagerLifecycleTests(unittest.IsolatedAsyncioTestCase):
    def test_io_measurement_rejects_failed_downloads(self):
        ensure_downloads_succeeded(
            {"result": [{"url": "https://example.com", "status": 200}]}
        )

        with self.assertRaises(RuntimeError):
            ensure_downloads_succeeded(
                {"result": [{"url": "https://example.com", "error": "failed"}]}
            )

    async def test_final_task_cannot_be_cancelled(self):
        manager = TaskManager()
        task = await manager.create_task(
            "esperar",
            {"seconds": 0},
            timeout=1,
        )
        task.status = TaskStatus.COMPLETED
        task.result = {"mensaje": "terminada"}

        result = await manager.cancel_task(task.id)

        self.assertEqual(result, "FINAL_STATE")
        self.assertEqual(task.status, TaskStatus.COMPLETED)
        self.assertEqual(task.result, {"mensaje": "terminada"})

    async def test_delete_returns_conflict_for_final_task(self):
        manager = TaskManager()
        task = await manager.create_task(
            "esperar",
            {"seconds": 0},
            timeout=1,
        )
        task.status = TaskStatus.COMPLETED

        with patch("app.api.tareas.task_manager", manager):
            with self.assertRaises(HTTPException) as raised:
                await cancel_task(task.id)

        self.assertEqual(raised.exception.status_code, 409)

    async def test_pending_task_can_be_cancelled(self):
        manager = TaskManager()
        task = await manager.create_task(
            "esperar",
            {"seconds": 0},
            timeout=1,
        )

        result = await manager.cancel_task(task.id)

        self.assertTrue(result)
        self.assertEqual(task.status, TaskStatus.CANCELLED)
        self.assertIsNotNone(task.finished_at)

    async def test_new_tasks_are_rejected_after_admission_stops(self):
        manager = TaskManager()
        manager.accepting_tasks = False

        with self.assertRaises(TaskManagerShuttingDownError):
            await manager.create_task(
                "esperar",
                {"seconds": 0},
                timeout=1,
            )

    async def test_post_returns_service_unavailable_during_shutdown(self):
        manager = TaskManager()
        manager.accepting_tasks = False
        request = TaskCreateRequest(
            type="esperar",
            payload={"seconds": 0},
            timeout=1,
        )

        with patch("app.api.tareas.task_manager", manager):
            with self.assertRaises(HTTPException) as raised:
                await create_task(request)

        self.assertEqual(raised.exception.status_code, 503)

    async def test_shutdown_waits_for_running_work_to_finish(self):
        manager = TaskManager()
        pool = WorkerPool(worker_count=1)
        with patch("app.core.worker_pool.task_manager", manager):
            task = await manager.create_task(
                "esperar",
                {"seconds": 0.05},
                timeout=5,
            )

            await pool.start()
            async def wait_until_running():
                while task.status == TaskStatus.PENDING:
                    await asyncio.sleep(0.001)

            await asyncio.wait_for(wait_until_running(), timeout=1)
            await pool.shutdown(timeout=1)

        self.assertEqual(task.status, TaskStatus.COMPLETED)

    async def test_shutdown_drains_work_and_cancels_after_timeout(self):
        manager = TaskManager()
        pool = WorkerPool(worker_count=1)
        with patch("app.core.worker_pool.task_manager", manager):
            running = await manager.create_task(
                "esperar",
                {"seconds": 1},
                timeout=5,
            )
            pending = await manager.create_task(
                "esperar",
                {"seconds": 0},
                timeout=5,
            )

            await pool.start()
            workers = list(pool.workers)
            await asyncio.sleep(0.05)
            await pool.shutdown(timeout=0.01)

            await asyncio.wait_for(manager.queue.join(), timeout=1)

        self.assertEqual(running.status, TaskStatus.CANCELLED)
        self.assertEqual(pending.status, TaskStatus.CANCELLED)
        self.assertTrue(all(worker.done() for worker in workers))


if __name__ == "__main__":
    unittest.main()
