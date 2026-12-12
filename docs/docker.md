# Docker Usage

Run from the project root using Docker Compose v2. Configure your existing `.env` file with API keys before starting.

```bash
docker compose up -d --build
```

The app is available at http://localhost:5000 by default. Set `PORT` in `.env` to use a different port.

## Updating and restarting

```bash
git pull
docker compose up -d --build
```

Compose reuses the dependency layer when requirements have not changed. A restart alone does not load new source code because source files are copied into the image. For unchanged source, use `docker compose restart`. For environment changes, use `docker compose up -d`.

## Persistent project data

The following host directories are bind-mounted:

| Host directory | Container directory | Contents |
| --- | --- | --- |
| `./cache` | `/app/cache` | Schema, prices and currencies |
| `./cached_inventories` | `/app/cached_inventories` | Offline inventory fixtures |
| `./data` | `/app/data` | Optional supplemental item metadata |

Compose creates missing directories. Files in those directories remain on the host when the container is removed or rebuilt. The source tree itself is not mounted.

## Migrate an existing manually created container

If the existing `tf2scanner` container was started with `docker run` without cache mounts, its downloaded cache may exist only inside the container. Stop it first and optionally copy its data into a separate backup directory. Review that backup before combining it with your existing host caches; do not overwrite newer host files blindly.

```bash
docker stop tf2scanner
backup_dir="$(mktemp -d ./tf2scanner-backup.XXXXXX)"
docker cp tf2scanner:/app/cache "$backup_dir/"
# Also copy /app/cached_inventories or /app/data if they contain needed files.
docker rm tf2scanner
docker compose up -d --build
```

If the container name is already managed by another Compose project, stop that project instead and check its mounts before migration.

## Logs

```bash
docker compose logs -f tf2scanner
```

Existing cache data remains in the mounted cache across rebuilds.
