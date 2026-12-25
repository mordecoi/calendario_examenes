"""python3 -m unittest discover -s server"""
import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import app

SUB = {'date': '2027-02-15', 'time': '19:00', 'div': 'A', 'subj': 'INGENIERÍA ECONÓMICA'}


class ServerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ['DB_PATH'] = str(Path(self.tmp.name) / 'test.db')
        app.Handler.log_message = lambda *a: None
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), app.Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f'http://127.0.0.1:{self.server.server_port}'

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.tmp.cleanup()

    def request(self, path, data=None, content_type='application/json'):
        req = urllib.request.Request(self.url + path, data=data,
                                     method='PUT' if data is not None else 'GET',
                                     headers={'Content-Type': content_type})
        try:
            with urllib.request.urlopen(req) as res:
                return res.status, res.read().decode()
        except urllib.error.HTTPError as e:
            with e:
                return e.code, e.read().decode()

    def test_save_and_read(self):
        self.assertTrue(json.loads(self.request('/api/subscriptions')[1])['missing'])
        body = json.dumps({'subscriptions': [SUB]}).encode()
        self.assertEqual(self.request('/api/subscriptions', body)[0], 200)
        saved = json.loads(self.request('/api/subscriptions')[1])
        self.assertEqual(saved, {'subscriptions': [SUB], 'missing': False})

    def test_rejects_bad_writes(self):
        for body in (b'no json', b'[]', b'{"subscriptions": [1]}'):
            self.assertEqual(self.request('/api/subscriptions', body)[0], 400, body)
        self.assertEqual(self.request('/api/subscriptions', b'{}', 'text/plain')[0], 415)
        self.assertEqual(self.request('/api/subscriptions', b' ' * (app.MAX_BODY + 1))[0], 413)
        for bad in ({'date': '15/02/2027'}, {'date': '2027-2-15'}, {'time': None}, {'div': 1}):
            body = json.dumps({'subscriptions': [{**SUB, **bad}]}).encode()
            self.assertEqual(self.request('/api/subscriptions', body)[0], 400, bad)
        self.assertIsNone(app.read_subscriptions())

    def test_import_keeps_saved_empty_list(self):
        app.write_subscriptions([])
        with self.assertRaises(SystemExit):
            app.import_subscriptions('no-se-usa.json', force=False)
        self.assertEqual(app.read_subscriptions(), [])

    def test_static_files(self):
        self.assertIn('name="backend" content="local"', self.request('/')[1])
        self.assertEqual(self.request('/js/app.js')[0], 200)
        self.assertEqual(self.request('/data/events.json')[0], 200)
        for path in ('/.git/config', '/server/app.py', '/README.md', '/js/../server/app.py'):
            self.assertEqual(self.request(path)[0], 404, path)

    def test_import_and_backup(self):
        source = Path(self.tmp.name) / 'subs.json'
        source.write_text(json.dumps({'subscriptions': [SUB]}), encoding='utf-8')
        app.import_subscriptions(str(source), force=False)
        with self.assertRaises(SystemExit):
            app.import_subscriptions(str(source), force=False)
        copy = Path(self.tmp.name) / 'copy.db'
        app.backup(str(copy))
        os.environ['DB_PATH'] = str(copy)
        self.assertEqual(app.read_subscriptions(), [SUB])


if __name__ == '__main__':
    unittest.main()
