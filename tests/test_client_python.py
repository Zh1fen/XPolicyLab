"""Interpreter paths must preserve virtualenv prefixes and HTTP health checks."""
import http.server
import json
from pathlib import Path
import subprocess
import tempfile
import threading
import unittest
import venv

from XPolicyLab.evaluation.catalog import Catalog
from XPolicyLab.evaluation.snapshot import FrozenCatalog
from XPolicyLab.evaluation.backends.libero import health_ready


class ClientPythonTests(unittest.TestCase):
    def test_venv_symlink_is_not_replaced_by_its_base_interpreter(self):
        with tempfile.TemporaryDirectory(prefix='robolab client ') as directory:
            root=Path(directory)
            environment=root/'client-env'
            venv.EnvBuilder(with_pip=False,symlinks=True).create(environment)
            python=environment/'bin/python'
            site=Path(subprocess.check_output([str(python),'-I','-c','import sysconfig;print(sysconfig.get_path("purelib"))'],text=True).strip())
            (site/'only_in_robolab_venv.py').write_text('marker = 314')
            workspace=root/'workspace';workspace.mkdir()
            catalog=Catalog.__new__(Catalog);catalog.root=workspace
            frozen=FrozenCatalog(dict(workspace=str(workspace),configuration={},checkpoint=None))
            script='import only_in_robolab_venv,sys,json;print(json.dumps([only_in_robolab_venv.marker,sys.prefix]))'
            for resolver in (catalog,frozen):
                path=resolver.executable('../client-env/bin/python')
                self.assertEqual(path,python)
                result=subprocess.run([str(path),'-I','-c',script],capture_output=True,text=True)
                self.assertEqual(result.returncode,0,result.stderr)
                self.assertEqual(json.loads(result.stdout),[314,str(environment)])
            wrong=subprocess.run([str(python.resolve()),'-I','-c',script],capture_output=True,text=True)
            self.assertNotEqual(wrong.returncode,0)

    def test_health_probe_sends_a_complete_http_health_request(self):
        paths=[]
        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                paths.append(self.path)
                self.send_response(200);self.send_header('Content-Length','3');self.end_headers();self.wfile.write(b'OK\n')
            def log_message(self,*args):pass
        with http.server.ThreadingHTTPServer(('127.0.0.1',0),Handler) as server:
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            try:
                self.assertTrue(health_ready('127.0.0.1',server.server_port))
                self.assertEqual(paths,['/healthz'])
            finally:server.shutdown();thread.join()


if __name__=='__main__':unittest.main()
