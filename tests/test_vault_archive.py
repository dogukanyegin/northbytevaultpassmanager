import base64
import importlib.util
import tempfile
import threading
import unittest
import urllib.request
import urllib.error
import zipfile
from pathlib import Path

ARCHIVE=Path(__file__).resolve().parents[1]/"download/northbyte-vault-file-edition-fixed-v2.zip"

class VaultArchiveTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        with zipfile.ZipFile(ARCHIVE) as z:
            self.assertIsNone(z.testzip())
            self.assertFalse(any(n.endswith('.pyc') for n in z.namelist()))
            z.extractall(self.root)
        spec=importlib.util.spec_from_file_location("nbv_fixture",self.root/"server.py")
        self.module=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.module)

    def test_private_files_are_not_public(self):
        self.module.USERS_FILE.write_text('{"version":1,"users":{}}')
        (self.module.VAULT_DIR/"fixture.nbv").write_text("test-only ciphertext")
        server=self.module.ThreadingHTTPServer(("127.0.0.1",0),self.module.Handler)
        worker=threading.Thread(target=server.serve_forever,daemon=True)
        worker.start()
        try:
            url=f"http://127.0.0.1:{server.server_port}"
            with urllib.request.urlopen(url+"/") as response:
                self.assertEqual(response.status,200)
            with urllib.request.urlopen(url+"/static/app.js") as response:
                self.assertIn(b"vault=decoded;currentVaultSalt=blob.salt;",response.read())
            for path in ("/data/users.json","/data/vaults/fixture.nbv","/server.py","/static/../data/users.json"):
                with self.subTest(path=path), self.assertRaises(urllib.error.HTTPError) as error:
                    urllib.request.urlopen(url+path)
                self.assertEqual(error.exception.code,404)
        finally:
            server.shutdown()
            server.server_close()
            worker.join(timeout=5)

    def test_vault_metadata_validation(self):
        enc=lambda value:base64.b64encode(value).decode()
        valid={"format":"NBV1","version":1,"kdf":"PBKDF2-SHA256","iterations":600000,
               "salt":enc(b"a"*16),"iv":enc(b"b"*12),"ciphertext":enc(b"c"*32)}
        self.assertEqual(self.module.sanitize_vault_blob(valid),valid)
        for name,bad in (("salt",""),("iv",enc(b"x"*8)),("iterations",1),("ciphertext","!"*24)):
            with self.subTest(field=name),self.assertRaises(ValueError):
                self.module.sanitize_vault_blob(dict(valid,**{name:bad}))
        with self.assertRaises(ValueError):
            self.module.scrypt_hash(enc(b"x"*31),valid["salt"])

if __name__=="__main__":
    unittest.main()
