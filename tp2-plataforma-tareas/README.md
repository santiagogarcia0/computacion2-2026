TP2 - Plataforma de Tareas Distribuidas
Santiago García
Computación II

Este trabajo práctico consiste en una plataforma de tareas distribuidas implementada en Python utilizando FastAPI y asyncio.

La aplicación permite recibir tareas mediante HTTP, encolarlas, ejecutarlas de forma concurrente utilizando un pool de workers y consultar su estado o resultado en cualquier momento.

El objetivo principal fue poner en práctica conceptos vistos durante el cursado como corrutinas, event loop, concurrencia, productor-consumidor, colas asíncronas y diferencias entre tareas I/O-bound y CPU-bound.

- TECNOLOGIAS UTILIZADAS
Python 3.12
FastAPI
asyncio
aiohttp
Docker
Docker Compose
Uvicorn

- ARQUITECTURA

Cliente HTTP
        |
        v
+-------------------+
| FastAPI           |
+-------------------+
        |
        v
+-------------------+
| Task Manager      |
+-------------------+
        |
        v
+-------------------+
| asyncio.Queue     |
+-------------------+
        |
        v
+-------------------+
| Pool Workers      |
| (4 workers)       |
+-------------------+
        |
        |
   +---------------+
   |               |
   v               v
Tareas I/O     Tareas CPU
(aiohttp)      (to_thread)
   |
   v
Resultado almacenado
en memoria

- FLUJO DE UNA TAREA
1) El cliente realiza un POST /tareas.
2) La API crea un ID único.
3) La tarea se almacena en memoria.
4) El ID de la tarea se agrega a una asyncio.Queue.
5) Un worker toma la tarea de la cola.
6) La tarea cambia su estado a ejecutando.
7) Se ejecuta según su tipo.
8) Se almacena el resultado.
9) El estado pasa a completada, fallida o cancelada.

Tipos de tarea implementados

- esperar
Simula una operación I/O utilizando:
await asyncio.sleep(...)

Se utilizó para probar:
* concurrencia
* cancelación
* timeouts

- descargar
Recibe una lista de URLs y las descarga concurrentemente utilizando:
* aiohttp y asyncio.gather()

Devuelve:
URL
código HTTP
tamaño descargado
tiempo empleado

- hashear
Tarea CPU-bound que aplica SHA-256 múltiples veces.
Se ejecuta mediante asyncio.to_thread() para evitar bloquear el event loop.
Esto mantiene libre el event loop, pero no implica paralelismo de código Python:
los threads comparten el GIL y no ejecutan bytecode Python en paralelo.

API
- Crear tarea:
POST /tareas

Ejemplo:
{
"type": "esperar",
"payload": {
"seconds": 10
},
"timeout": 30
}

* Listar tareas: GET /tareas

* Consultar tarea: GET /tareas/{id}

* Cancelar tarea: DELETE /tareas/{id}

* Estadísticas: GET /estadisticas
 
EJEMPLOS DE USO CON CURL
Crear tarea
curl -X POST "http://127.0.0.1:8000/tareas" \
  -H "Content-Type: application/json" \
  -d '{
    "type":"esperar",
    "payload":{
      "seconds":10
    },
    "timeout":30
}'

* Obtener estadísticas: curl http://127.0.0.1:8000/estadisticas
 
* Consultar tarea: curl http://127.0.0.1:8000/tareas/ID

* Cancelar una tarea: curl -X DELETE http://127.0.0.1:8000/tareas/ID
  Devuelve 409 si la tarea ya está completada, fallida o cancelada.

Decisiones de diseño
¿Por qué asyncio.Queue y no queue.Queue?
Elegí asyncio.Queue porque todo el sistema está basado en corrutinas.
Los workers consumen tareas utilizando:
await queue.get() sin bloquear el event loop.
Si hubiera utilizado queue.Queue, los workers podrían bloquear el hilo principal mientras esperan tareas.

¿Cómo evité que una tarea CPU-bound congele la API?
Las tareas de hash se ejecutan mediante: asyncio.to_thread()
Esto mueve el cálculo a un thread separado.
De esta forma el event loop queda libre para seguir atendiendo peticiones HTTP.
El GIL (Global Interpreter Lock) limita a un thread a ejecutar bytecode Python
a la vez. Por eso `to_thread` evita bloquear el event loop, pero no acelera
necesariamente el cálculo CPU-bound ni proporciona paralelismo real para Python.
Para paralelismo de CPU se podría usar `ProcessPoolExecutor`, con el costo de
crear procesos y serializar datos.

¿Cómo implementé la cancelación?
Cada tarea en ejecución queda registrada dentro del TaskManager.
Cuando llega:
HTTP
DELETE /tareas/{id}

se busca la corrutina asociada y se ejecuta:
task.cancel()
Luego la tarea pasa al estado cancelada
Si ya está en un estado final, se responde 409 y se conserva su resultado.

¿Qué pasa si un worker lanza una excepción?
Cada worker tiene manejo de excepciones mediante:
try:
...
except:
...

Si ocurre un error:
- la tarea pasa a estado fallida
- se almacena el mensaje de error
- el worker sigue funcionando normalmente

De esta manera una tarea defectuosa no rompe todo el sistema.

MEDICIONES

Las mediciones se pueden repetir contra la API. Para habilitar temporalmente
los endpoints de prueba de event loop:

```bash
TP2_ENABLE_BENCHMARK_ENDPOINTS=1 docker compose up --build -d
docker compose exec -T api python scripts/measurements.py --measurement io
docker compose exec -T api python scripts/measurements.py --measurement event-loop
docker compose exec -T api python scripts/measurements.py --measurement pool
```

En PowerShell, antes de `docker compose up`, usar:
`$env:TP2_ENABLE_BENCHMARK_ENDPOINTS="1"`.
Los endpoints `/prueba-bloqueo` y `/prueba-executor` solo se registran cuando
esa variable está habilitada. Por seguridad, permanecen desactivados por defecto.

El script `scripts/measurements.py` informa los tiempos medidos en esa ejecución.
En la medición I/O espera cada una de las 20 tareas de una URL antes de enviar la
siguiente y luego compara ese tiempo con una tarea que descarga las 20 URLs a la
vez. Se pueden indicar URLs propias repitiendo `--url URL`.

- Medición 1 - Concurrencia I/O

Corrida reproducible contra la API en WSL Ubuntu, usando 20 veces
`https://example.com`:

| Método | Tiempo |
|---|---:|
| 20 tareas de una URL, enviadas y esperadas secuencialmente | 5.353 s |
| 1 tarea con 20 URLs descargadas concurrentemente | 0.412 s |
| Speedup | 13.00x |

El speedup y los tiempos varían según la red y las URLs; el script calcula los
valores de cada corrida. Estos valores reemplazan la medición anterior con
`aiohttp` fuera de la API.

- Medición 2 - Event loop bloqueado
Se ejecuta el mismo hash pesado (50 millones de iteraciones) mediante dos rutas:

| Implementación | POST hash | GET /tareas concurrente |
|---|---:|---:|
| Sin executor | 34.939 s | 34.839 s |
| Con `asyncio.to_thread` | 31.887 s | 0.015 s |

Conclusión
Cuando el cálculo corre directamente dentro de una corrutina, bloquea el event loop.

Al moverlo a un thread usando:
asyncio.to_thread()
el cálculo tarda lo mismo, pero la API continúa respondiendo normalmente.

Esta fue una de las diferencias más interesantes observadas durante el trabajo.
Son mediciones de una corrida del script en WSL Ubuntu; los tiempos varían según
la máquina. `to_thread` permite que responda el event loop, pero el GIL impide
interpretar esto como paralelismo real del cálculo Python.

Medición 3 - Techo del pool
Pool configurado con 4 workers. Todas las tareas duraban 10 segundos.

| Cantidad de tareas | Tiempo |
|---:|---:|
| 4 | 10.250 s |
| 8 | 20.211 s |
| 16 | 40.099 s |
| 32 | 80.261 s |

Conclusión
El tiempo aumenta casi linealmente con la cantidad de tareas.
Esto ocurre porque solamente existen 4 workers. Cuando llegan más tareas que workers disponibles, las restantes quedan esperando en la asyncio.Queue.
El cuello de botella observado fue justamente el tamaño del pool.

CONCEPTOS DEL CURSO APLICADOS

Productor - consumidor:
La API genera tareas y los workers las consumen desde una cola compartida.
Se utilizó el mismo patrón visto en clase, pero implementado con corrutinas.

Event loop:
Toda la aplicación funciona sobre un único event loop de asyncio.
Los cambios de ejecución ocurren únicamente cuando aparece un:
await

Corrutinas
Los workers son corrutinas creadas mediante:
asyncio.create_task()

I/O Multiplexing
FastAPI y asyncio permiten atender múltiples conexiones concurrentemente utilizando el event loop sin crear un thread por cliente.

CPU-bound vs I/O-bound
El trabajo permitió observar claramente la diferencia entre:
operaciones de red (I/O-bound)
cálculos intensivos (CPU-bound)
y entender por qué asyncio resuelve muy bien una de ellas pero no la otra.

Persistencia
Al cerrar la aplicación:
CTRL + C
o mediante señales del sistema:
SIGINT, SIGTERM
se genera automáticamente un archivo: estado_<timestamp>.json
dentro de: dumps/

Durante el apagado no se aceptan nuevas tareas; las tareas pendientes se marcan
canceladas, las que están ejecutándose tienen hasta
`TP2_SHUTDOWN_TIMEOUT_SECONDS` segundos para terminar y luego se cancelan antes
de guardar el JSON. El valor predeterminado del límite es 10 segundos.

Además, al iniciar la aplicación se informa por log si existen dumps previos.

Cómo ejecutar el proyecto
Docker
Desde la raíz del proyecto: docker compose up --build
La API quedará disponible en: http://localhost:8000

Swagger:
http://localhost:8000/docs

LIMITACIONES CONOCIDAS
El estado vive únicamente en memoria.
No existe base de datos.
Si se reinicia la aplicación, las tareas en ejecución se pierden.
Cancelar la espera de `asyncio.to_thread` no puede detener el thread que ya está
ejecutando el hash; ese cálculo puede continuar hasta terminar.
No existe límite de tamaño para la cola de tareas.

LO QUE APRENDÍ
Este trabajo me ayudó a entender mucho mejor para qué sirve realmente asyncio y cuáles son sus límites.
Antes de hacerlo pensaba que asyncio resolvía cualquier problema de concurrencia, pero durante la implementación pude ver que funciona muy bien para operaciones I/O-bound y que para tareas CPU-bound es necesario utilizar threads o procesos para evitar bloquear el event loop.
También me sirvió para entender mejor el patrón productor-consumidor, el uso de colas compartidas y cómo se puede construir un sistema que atienda muchas tareas concurrentemente sin crear un thread por cada una.
Por último, trabajar con Docker fue útil porque permitió ejecutar toda la aplicación de forma reproducible y simplificó bastante la puesta en marcha del proyecto.