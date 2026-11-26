import asyncio
import uuid
from datetime import datetime

from app.models.task import Task, TaskStatus


class TaskManagerShuttingDownError(Exception):
    """Raised when a new task is submitted while the service is stopping."""


class TaskManager:
    """
    Mantiene:

    - Diccionario de tareas
    - Cola de ejecución
    - Referencias a corrutinas ejecutándose
    """

    def __init__(self):

        self.tasks: dict[str, Task] = {}

        self.queue: asyncio.Queue[str | None] = asyncio.Queue()

        self.running_coroutines: dict[str, asyncio.Task[None]] = {}

        self.accepting_tasks = True

    async def create_task(
        self,
        task_type: str,
        payload: dict,
        timeout: int
    ):

        if not self.accepting_tasks:
            raise TaskManagerShuttingDownError

        task_id = str(uuid.uuid4())

        task = Task(
            id=task_id,
            task_type=task_type,
            payload=payload,
            timeout=timeout
        )

        self.tasks[task_id] = task

        await self.queue.put(task_id)

        return task

    def get_task(self, task_id: str):

        return self.tasks.get(task_id)

    def list_tasks(self):

        return list(self.tasks.values())
    async def cancel_task(self, task_id: str):

        task = self.tasks.get(task_id)

        if task is None:
            return None

        final_states = {
            TaskStatus.COMPLETED,
            TaskStatus.FAILED,
            TaskStatus.CANCELLED
        }

        # Una tarea terminada no puede volver atrás
        if task.status in final_states:
            return "FINAL_STATE"

        running = self.running_coroutines.get(task_id)

        if running:
            running.cancel()
        else:
            task.finished_at = datetime.utcnow()

        task.status = TaskStatus.CANCELLED

        return True