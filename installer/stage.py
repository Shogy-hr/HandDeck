"""Puts together everything the setup installs, in build/stage (run on the Windows build machine).

Python comes from python.org and the packages from PyPI, each checked against a fixed SHA-256, so the setup
holds exactly these files and nothing is downloaded when a player first starts HandDeck.

    python installer/stage.py [version]      (no version = the one in HandDeck/app/handdeck/main.py; a test build
                                             is 1.2.3-test.4, a release 1.2.3)
"""
import hashlib
import os
import re
import shutil
import subprocess
import sys
import urllib.request
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
SRC = os.path.join(REPO, "HandDeck")
BUILD = os.path.join(REPO, "build")
STAGE = os.path.join(BUILD, "stage")

PY_URL = "https://www.python.org/ftp/python/3.12.10/python-3.12.10-embeddable-amd64.zip"
PY_SHA256 = "156c7eea90d58cd7e91a23f28a0056616b13e9f4cf4901b7b99b837b7848c6da"


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def main():
    main_py = os.path.join(SRC, "app", "handdeck", "main.py")
    src_version = re.search(r'^VERSION = "([^"]+)"', open(main_py, encoding="utf-8").read(), re.M).group(1)
    version = (sys.argv[1].strip() if len(sys.argv) > 1 else "") or src_version
    if not re.fullmatch(r"\d+\.\d+\.\d+(-test\.\d+)?", version):
        sys.exit("version must look like 1.2.3 (a release) or 1.2.3-test.4 (a test build), not %r" % version)
    shutil.rmtree(BUILD, ignore_errors=True)
    os.makedirs(STAGE)

    # Python
    pyzip = os.path.join(BUILD, "python.zip")
    urllib.request.urlretrieve(PY_URL, pyzip)
    got = sha256(pyzip)
    if got != PY_SHA256:
        sys.exit("python.org download does not match the fixed SHA-256 (got %s)" % got)
    pydir = os.path.join(STAGE, "py")
    with zipfile.ZipFile(pyzip) as z:
        z.extractall(pydir)
    pth = [f for f in os.listdir(pydir) if f.endswith("._pth")][0]
    with open(os.path.join(pydir, pth), "w", newline="\r\n") as f:
        f.write("python312.zip\n.\nLib\\site-packages\n..\\app\nimport site\n")

    # packages
    wheels = os.path.join(BUILD, "wheels")
    subprocess.check_call([sys.executable, "-m", "pip", "download", "--no-deps", "--only-binary=:all:", "--require-hashes",
                           "-r", os.path.join(HERE, "requirements-win.txt"), "-d", wheels])
    site = os.path.join(pydir, "Lib", "site-packages")
    os.makedirs(site)
    for w in sorted(os.listdir(wheels)):
        with zipfile.ZipFile(os.path.join(wheels, w)) as z:
            z.extractall(site)
        print("bundled", w)
    # test suites and type stubs of the packages are never used by HandDeck: leave them out (a smaller setup)
    removed = 0
    for root, dirs, files in os.walk(site, topdown=False):
        for d in dirs:
            if d in ("tests", "__pycache__"):
                shutil.rmtree(os.path.join(root, d), ignore_errors=True)
                removed += 1
        for f in files:
            if f.endswith(".pyi"):
                os.remove(os.path.join(root, f))
    print("left out %d test and cache folders" % removed)

    # HandDeck itself
    shutil.copytree(os.path.join(SRC, "app"), os.path.join(STAGE, "app"),
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "input", "mock_game_*"))
    if version != src_version:
        p = os.path.join(STAGE, "app", "handdeck", "main.py")
        s = open(p, encoding="utf-8").read().replace('VERSION = "%s"' % src_version, 'VERSION = "%s"' % version, 1)
        open(p, "w", encoding="utf-8").write(s)
    for name in ("handdeck.ico", "README.txt", "THIRD-PARTY.txt", "LICENSE-CIG-Developer-Terms.txt"):
        shutil.copy(os.path.join(SRC, name), STAGE)
    shutil.copy(os.path.join(REPO, "LICENSE"), os.path.join(STAGE, "LICENSE-GPL-3.0.txt"))
    shutil.copy(os.path.join(HERE, "PRIVACY.txt"), STAGE)

    print("staged HandDeck", version)
    env = os.environ.get("GITHUB_ENV")
    if env:
        with open(env, "a") as f:
            f.write("HD_VERSION=%s\n" % version)
            f.write("HD_NUMVER=%s\n" % version.split("-")[0])      # Windows' version fields take numbers only


if __name__ == "__main__":
    main()
