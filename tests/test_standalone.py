import ast
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import support  # noqa: E402

STDLIB = {
    "argparse", "bisect", "collections", "datetime", "difflib", "fnmatch", "hashlib", "io", "itertools", "json",
    "math", "os", "plistlib", "posixpath", "re", "shutil", "stat", "string", "struct", "sys", "textwrap", "time",
    "unicodedata", "xml",
}
NETWORK = {"socket", "ssl", "http", "urllib", "urllib2", "urllib3", "requests", "ftplib", "smtplib", "telnetlib",
           "xmlrpc", "asyncio", "aiohttp", "httpx", "subprocess", "webbrowser", "ctypes"}


class Standalone(unittest.TestCase):
    def test_runs_alone_in_an_empty_folder(self):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder)
        script = os.path.join(folder, "clinic.py")
        shutil.copy(support.SCRIPT, script)
        app = support.copy_sample(self, "android-problems")
        result = support.run("audit", app, "--json", script=script, cwd=folder)
        self.assertEqual(result.returncode, 1, result.stderr)
        data = json.loads(result.stdout)
        self.assertIn("AND-TARGET-SDK:target@app", {f["id"] for f in data["findings"]})
        for command in ("drafts", "checklist", "fix"):
            self.assertEqual(support.run(command, app, script=script, cwd=folder).returncode, 0)
        self.assertEqual(sorted(os.listdir(folder)), ["clinic.py"])

    def test_imports_only_stdlib_and_nothing_that_talks_to_the_network(self):
        with open(support.SCRIPT, encoding="utf-8") as fh:
            tree = ast.parse(fh.read())
        modules = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                modules.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                self.assertEqual(node.level, 0)
                modules.add(node.module.split(".")[0])
            elif isinstance(node, ast.Call) and getattr(node.func, "id", None) == "__import__":
                self.fail("dynamic import at line %d" % node.lineno)
        self.assertEqual(modules - STDLIB, set())
        self.assertEqual(modules & NETWORK, set())

    def test_no_url_is_ever_fetched(self):
        with open(support.SCRIPT, encoding="utf-8") as fh:
            source = fh.read()
        for word in ("urlopen", "socket.", "http.client", "requests.get", "importlib"):
            self.assertNotIn(word, source)


if __name__ == "__main__":
    unittest.main()
