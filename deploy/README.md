# Self-hosted (mini PC + Tailscale)

La web y la API corren en `127.0.0.1:8087` y se publican solo dentro de Tailscale.
GitHub Pages sigue funcionando igual que antes.

> Las dos versiones **no se sincronizan entre sí**: después de importar, usá solo una.

## Instalar

Requisito: Docker con el plugin compose y el repo clonado en `~/calendario_examenes`.

```bash
mkdir -p ~/calendario-datos
UID_GID="$(id -u):$(id -g)" docker compose -f deploy/docker-compose.yml up -d
```

El contenedor arranca solo después de un reinicio (`restart: unless-stopped`).

Después:

```bash
python3 server/app.py import            # trae las inscripciones de la rama data
tailscale serve status                  # revisar que no haya nada publicado en 443
sudo tailscale serve --bg 8087          # HTTPS solo para tu Tailscale (no usar funnel)
```

## Actualizar fechas

`git pull` en la mini PC. Los cambios en `events.json` se ven al recargar; si cambió
`server/`, `docker restart calendario-calendario-1`.

## Backup

```bash
python3 server/app.py backup ~/calendario-datos/backup.db
```

Esa copia queda en el mismo disco: pasala a otro equipo.

## Volver atrás

```bash
sudo tailscale serve --https=443 off
docker compose -f deploy/docker-compose.yml down
```

Los datos quedan en `~/calendario-datos`.
