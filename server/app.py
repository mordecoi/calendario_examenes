#!/usr/bin/env python3
"""Servidor self-hosted del calendario: web estática + inscripciones en SQLite.

Solo usa la biblioteca estándar de Python (3.10 o superior).

    python3 server/app.py                  # arranca el servidor
    python3 server/app.py import [origen]  # importa subscriptions.json (URL o archivo)
    python3 server/app.py export           # imprime las inscripciones en JSON
    python3 server/app.py backup destino   # copia consistente de la base

Variables de entorno: HOST (127.0.0.1), PORT (8087), DB_PATH
(~/calendario-datos/calendario.db).
"""
import json
import os
import re
import sqlite3
import sys
import urllib.request
from contextlib import closing
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CLOUD_URL = ('https://raw.githubusercontent.com/mordecoi/calendario_examenes/'
             'data/subscriptions.json')
MAX_BODY = 64 * 1024
# Lista cerrada de lo que se sirve: nada de .git, server/ ni deploy/
PUBLIC = re.compile(r'index\.html|data/events\.json|js/[A-Za-z]+\.js')
TYPES = {
    '.html': 'text/html; charset=utf-8',
    '.js': 'text/javascript; charset=utf-8',
    '.json': 'application/json; charset=utf-8',
}


def db_path():
    default = Path.home() / 'calendario-datos' / 'calendario.db'
    return Path(os.environ.get('DB_PATH') or default)


def connect():
    path = db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=10)
    db.execute('CREATE TABLE IF NOT EXISTS state ('
               'id INTEGER PRIMARY KEY CHECK (id = 1), '
               'subscriptions TEXT NOT NULL, updated_at TEXT NOT NULL)')
    return db


def read_subscriptions():
    """Devuelve la lista guardada, o None si todavía no se guardó nada."""
    with closing(connect()) as db:
        row = db.execute('SELECT subscriptions FROM state WHERE id = 1').fetchone()
    return json.loads(row[0]) if row else None


def valid_event(event):
    """La web usa estos campos para identificar, ordenar y mostrar cada fecha."""
    if not isinstance(event, dict) or not all(
            isinstance(event.get(k), str) for k in ('date', 'time', 'div', 'subj')):
        return False
    try:
        datetime.strptime(f"{event['date']} {event['time']}", '%Y-%m-%d %H:%M')
    except ValueError:
        return False
    # strptime acepta "2027-2-5"; la web ordena como texto y necesita ceros
    return len(event['date']) == 10 and len(event['time']) == 5 and bool(event['subj'])


def validate(subscriptions):
    if not isinstance(subscriptions, list) or not all(map(valid_event, subscriptions)):
        raise ValueError('subscriptions tiene que ser una lista de fechas')
    return subscriptions


def write_subscriptions(subscriptions):
    validate(subscriptions)
    now = datetime.now(timezone.utc).isoformat()
    with closing(connect()) as db, db:
        db.execute('INSERT INTO state (id, subscriptions, updated_at) VALUES (1, ?, ?) '
                   'ON CONFLICT (id) DO UPDATE SET subscriptions = excluded.subscriptions, '
                   'updated_at = excluded.updated_at',
                   (json.dumps(subscriptions, ensure_ascii=False), now))


class Handler(BaseHTTPRequestHandler):
    timeout = 30  # corta conexiones colgadas

    def reply(self, status, body, content_type=TYPES['.json']):
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(body)

    def do_GET(self):
        path = self.path.split('?', 1)[0].lstrip('/') or 'index.html'
        if path == 'api/subscriptions':
            subs = read_subscriptions()
            return self.reply(200, {'subscriptions': subs or [], 'missing': subs is None})
        if not PUBLIC.fullmatch(path) or not (ROOT / path).is_file():
            return self.reply(404, {'error': 'no existe'})
        body = (ROOT / path).read_bytes()
        if path == 'index.html':
            # Le avisa a la web que use esta API en vez de GitHub
            body = body.replace(b'<head>', b'<head>\n    <meta name="backend" content="local">', 1)
        self.reply(200, body, TYPES[Path(path).suffix])

    do_HEAD = do_GET

    def do_PUT(self):
        if self.path != '/api/subscriptions':
            return self.reply(404, {'error': 'no existe'})
        # Exigir JSON impide que otra página escriba desde el navegador (CORS)
        if self.headers.get_content_type() != 'application/json':
            return self.reply(415, {'error': 'se espera application/json'})
        try:
            length = int(self.headers.get('Content-Length', ''))
            if not 0 <= length <= MAX_BODY:
                return self.reply(413, {'error': 'demasiado grande'})
            data = json.loads(self.rfile.read(length))
            write_subscriptions(data.get('subscriptions') if isinstance(data, dict) else None)
        except ValueError as e:
            return self.reply(400, {'error': str(e)})
        self.reply(200, {'ok': True})


def import_subscriptions(source, force):
    if read_subscriptions() is not None and not force:
        sys.exit('Ya hay inscripciones guardadas. Usá --force para reemplazarlas.')
    if source.startswith('https://'):
        with urllib.request.urlopen(source, timeout=20) as res:
            data = json.load(res)
    else:
        data = json.loads(Path(source).read_text(encoding='utf-8'))
    write_subscriptions(data['subscriptions'])
    print(f"Importadas {len(data['subscriptions'])} inscripciones en {db_path()}")


def backup(destination):
    with closing(connect()) as source, closing(sqlite3.connect(destination)) as target:
        source.backup(target)
    print(f'Copia guardada en {destination}')


def serve():
    host = os.environ.get('HOST', '127.0.0.1')
    port = int(os.environ.get('PORT', '8087'))
    connect().close()  # falla al arrancar si la base no se puede escribir
    with ThreadingHTTPServer((host, port), Handler) as server:
        print(f'Calendario en http://{host}:{port} (base: {db_path()})', flush=True)
        server.serve_forever()


def main(argv):
    force = '--force' in argv
    args = [a for a in argv if a != '--force']
    command = args[0] if args else 'serve'
    if command == 'serve':
        serve()
    elif command == 'import':
        import_subscriptions(args[1] if len(args) > 1 else CLOUD_URL, force)
    elif command == 'export':
        print(json.dumps({'subscriptions': read_subscriptions() or []},
                         ensure_ascii=False, indent=2))
    elif command == 'backup' and len(args) == 2:
        backup(args[1])
    else:
        sys.exit(__doc__)


if __name__ == '__main__':
    main(sys.argv[1:])
