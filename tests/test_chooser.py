import http.client
import json
import re
import tempfile
import threading
import unittest
from pathlib import Path
from uuid import uuid4

from examples.box import box
from history import Store
from model import serve, VIEWER
from printing import mesh, write_3mf


@unittest.skipUnless((VIEWER / "app.js").exists(), "Build viewer first")
class TestChooser(unittest.TestCase):
    def test_cancel_import_and_block_replacement(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "block.3mf"
            with path.open("wb") as f:
                write_3mf(f, [("block", mesh("block", box()["shapes"]["box"], 0))])
            choices = iter([None, [path, path]])
            ready = threading.Event()

            class Adapter:
                def ready(self, url, shutdown):
                    self.address = url.split("/")[2]
                    self.stop = shutdown
                    ready.set()

                def choose_mesh(self):
                    return next(choices)

            adapter = Adapter()

            def run():
                store = Store(folder)
                try:
                    serve(store, store.bind(str(uuid4())), adapter)
                finally:
                    store.db.close()

            thread = threading.Thread(target=run, daemon=True)
            thread.start()
            self.assertTrue(ready.wait(5))
            try:
                conn = http.client.HTTPConnection(adapter.address, timeout=5)
                conn.request("GET", "/")
                page = conn.getresponse().read().decode()
                token = re.search('name="panel" content="([^"]+)"', page)[1]
                headers = {"X-Panel": token, "Origin": "http://" + adapter.address}

                def request():
                    conn.request("POST", "/choose-mesh", "{}", headers)
                    response = conn.getresponse()
                    return response.status, json.loads(response.read())

                self.assertEqual(request(), (200, {}))
                self.assertEqual(request()[1]["parts"], 2)
                self.assertEqual(request()[0], 409)
                conn.close()
            finally:
                adapter.stop()
                thread.join(5)
