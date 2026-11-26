from fastapi import APIRouter, HTTPException

from app.core.container import task_manager
from app.core.task_manager import TaskManagerShuttingDownError
from app.models.schemas import TaskCreateRequest
from app.models.task import TaskStatus

router = APIRouter()


@router.post("/tareas")
async def create_task(request: TaskCreateRequest):

    try:
        task = await task_manager.create_task(
            task_type=request.type,
            payload=request.payload,
            timeout=request.timeout
        )
    except TaskManagerShuttingDownError as error:
        raise HTTPException(
            status_code=503,
            detail="El servidor está apagándose y no acepta tareas nuevas"
        ) from error

    return {
        "id": task.id,
        "status": task.status
    }


@router.get("/tareas")
async def get_tasks(status: str | None = None):

    tasks = task_manager.list_tasks()

    if status:

        tasks = [
            task
            for task in tasks
            if task.status == status
        ]

    return [
        {
            "id": task.id,
            "type": task.task_type,
            "status": task.status,
            "timeout": task.timeout,
            "created_at": task.created_at
        }
        for task in tasks
    ]


@router.get("/tareas/{task_id}")
async def get_task(task_id: str):

    task = task_manager.get_task(task_id)

    if task is None:
        raise HTTPException(404, "Tarea no encontrada")

    return task.__dict__


@router.delete("/tareas/{task_id}")
async def cancel_task(task_id: str):

    result = await task_manager.cancel_task(
        task_id
    )

    if result is None:

        raise HTTPException(
            status_code=404,
            detail="Tarea no encontrada"
        )

    if result == "FINAL_STATE":

        raise HTTPException(
            status_code=409,
            detail="La tarea ya finalizó y no puede cancelarse"
        )

    return {
        "mensaje": "Tarea cancelada"
    }