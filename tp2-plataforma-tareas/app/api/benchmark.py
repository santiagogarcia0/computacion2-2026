from fastapi import APIRouter

from scripts.hash_con_executor import hash_pesado_con_executor
from scripts.hash_sin_executor import hash_pesado_sin_executor

router = APIRouter()


@router.post("/prueba-bloqueo")
async def prueba_bloqueo():
    await hash_pesado_sin_executor()
    return {"resultado": "terminado"}


@router.post("/prueba-executor")
async def prueba_executor():
    await hash_pesado_con_executor()
    return {"resultado": "terminado"}
