import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile

TESTS = os.path.dirname(os.path.abspath(__file__))
PACKAGE = os.path.dirname(TESTS)
SCRIPT = os.path.join(PACKAGE, "scripts", "clinic.py")
REFERENCE = os.path.join(PACKAGE, "reference", "guidelines.md")
EXAMPLES = os.path.join(PACKAGE, "examples")
FIXTURES = os.path.join(TESTS, "fixtures")


def sample(name):
    path = os.path.join(EXAMPLES, name)
    return path if os.path.isdir(path) else os.path.join(FIXTURES, name)


def run(*args, script=SCRIPT, cwd=None):
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    return subprocess.run([sys.executable, "-I", script] + list(args), cwd=cwd, env=env,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, timeout=120)


def audit(path, *extra):
    result = run("audit", path, "--json", *extra)
    if result.returncode not in (0, 1):
        raise AssertionError("audit failed (%d): %s" % (result.returncode, result.stderr))
    return json.loads(result.stdout), result.returncode


_module = None


def clinic():
    global _module
    if _module is None:
        sys.dont_write_bytecode = True
        spec = importlib.util.spec_from_file_location("clinic", SCRIPT)
        _module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(_module)
    return _module


def snapshot(root):
    """Map every file under root to the hash of its bytes."""
    out = {}
    for folder, dirs, files in os.walk(root):
        for name in files:
            full = os.path.join(folder, name)
            with open(full, "rb") as fh:
                out[os.path.relpath(full, root)] = hashlib.sha256(fh.read()).hexdigest()
    return out


def copy_sample(test, name):
    tmp = tempfile.mkdtemp()
    test.addCleanup(shutil.rmtree, tmp)
    dest = os.path.join(tmp, name)
    shutil.copytree(sample(name), dest)
    return dest
