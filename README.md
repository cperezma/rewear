# ReWear · Tu armario digital

Aplicación web para organizar las prendas de un usuario, crear looks y obtener recomendaciones de combinaciones.
Proyecto final de **Ampliación de Bases de Datos** (Grado en Ingeniería del Software, Universidad Loyola, curso 2026/2027).

| Tecnología | Papel en el sistema |
|---|---|
| **Django** | Interfaz web y lógica de negocio; coordina las bases de datos |
| **SQL (SQLite)** | Fuente de verdad: usuarios, prendas y looks |
| **Redis** | Códigos OTP con expiración, caché con TTL e invalidación, sesiones |
| **MongoDB** (PyMongo) | Historial/actividad con estructura flexible, CRUD y dashboard con agregaciones |
| **Neo4j** (Cypher) | Grafo de prendas y looks para recomendar combinaciones |
| **Docker Compose** | Un contenedor por servicio, red interna, volúmenes y `.env` |

## Requisitos previos
- Docker y Docker Compose v2 (`docker compose version`).
- Puertos libres: 8000 (web), 6379 (Redis), 27017 (MongoDB), 7474 y 7687 (Neo4j).

## Arranque desde cero
```bash
# 1. Obtener el proyecto
git clone <repositorio> && cd rewear

# 2. Configurar variables de entorno (el .env real NO se sube al repositorio)
cp .env.example .env

# 3. Construir y levantar los servicios
docker compose up --build -d
docker compose ps            # todos deben aparecer "healthy" (Neo4j tarda ~40 s)

# 4. Los datos de ejemplo se cargan solos (CARGAR_DATOS_EJEMPLO=1). Para recargarlos a mano:
docker compose exec web python manage.py cargar_datos

# 5. Comprobación rápida
sh scripts/comprobar_despliegue.sh
```
Para empezar de cero (borra todos los datos): `docker compose down -v`.

## Acceso
| Servicio | URL | Notas |
|---|---|---|
| Aplicación | http://localhost:8000 | usuarios `ana`, `luis`, `marta` y `admin` |
| Estado de los servicios | http://localhost:8000/salud/ | JSON con SQL, Redis, MongoDB y Neo4j |
| Panel de administración | http://localhost:8000/panel/ | solo `admin` (métricas de las 4 bases de datos) |
| Neo4j Browser | http://localhost:7474 | usuario y contraseña del `.env` (`bolt://localhost:7687`) |

Contraseña de los usuarios de prueba: el valor de `DEMO_PASSWORD` en `.env` (por defecto `rewear-demo-2026`).
Inicio de sesión en **dos pasos**: usuario/contraseña y código OTP. Con `OTP_MOSTRAR_EN_PANTALLA=1` el código se
muestra en la propia página (modo demostración); además se imprime en `docker compose logs web`.

## Qué hace cada base de datos (y dónde verlo)
- **Redis**: `docker compose exec redis redis-cli -a <REDIS_PASSWORD>`
  - `KEYS otp:*` · `TTL otp:usuario:1` · `HGETALL otp:usuario:1` — códigos OTP con expiración y límite de intentos.
  - `KEYS cache:*` · `TTL cache:dash:1:resumen` — caché del dashboard y de las recomendaciones (se invalida al modificar datos).
- **MongoDB**: `docker compose exec mongo mongosh -u <MONGO_USER> -p <MONGO_PASSWORD> --authenticationDatabase admin rewear`
  - `db.actividad.find().sort({fecha:-1}).limit(3)` · `db.actividad.countDocuments()`
  - CRUD desde la web: *Historial* (editar nota, borrar evento, vaciar historial) y *La usé hoy* / *Usé este look*.
- **Neo4j** (en Neo4j Browser):
  - `MATCH path = (u:Usuario {username: 'ana'})-[:CREO]->(l:Look)-[:INCLUYE]->(p:Prenda) RETURN path` (hay que devolver el camino para que Neo4j Browser dibuje las relaciones)
  - Las consultas de recomendación están en `armario/services/neo4j_service.py`.
- **SQL**: `docker compose exec web python manage.py dbshell` (o el admin de Django en `/admin/`).

## Comandos útiles
```bash
docker compose exec web python manage.py estado_bases        # contenido de las 4 bases (evidencias)
docker compose exec web python manage.py medir_cache         # tiempos con y sin caché Redis (evidencias)
docker compose exec web python manage.py reconstruir_grafo   # recrea Neo4j desde SQL
docker compose exec web python manage.py test                # pruebas unitarias (no requieren los servicios)
docker compose logs -f web
```

## Guion de demostración
1. `docker compose ps` — servicios activos.
2. Iniciar sesión como `ana` → mostrar el OTP; en `redis-cli`: `KEYS otp:*` y `TTL otp:usuario:<id>`.
3. *Recomendaciones* → elegir «Vaquero azul» dos veces: la segunda sale de Redis (`KEYS cache:*`).
4. Abrir un look y pulsar *Usé este look hoy* → en `mongosh`: `db.actividad.find().sort({fecha:-1}).limit(1)`.
5. Crear un look nuevo → en Neo4j Browser aparece el nodo `:Look` y sus relaciones `:INCLUYE`.
6. *Estadísticas* → agregaciones de MongoDB; entrar como `admin` → *Panel*.

## Decisiones de diseño
- SQL es la **única fuente de verdad**. Redis, MongoDB y Neo4j guardan datos derivados o complementarios;
  el grafo puede borrarse y reconstruirse con `reconstruir_grafo`.
- Si un servicio auxiliar cae, la aplicación sigue funcionando y lo indica (excepto el OTP, que depende de Redis por diseño).
- Sin credenciales en el repositorio: `.env` se ignora y se entrega `.env.example`.
