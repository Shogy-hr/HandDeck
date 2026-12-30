"""Builds build/stage/py/HandDeck.exe from handdeck.c (run on the Windows build machine, in a Visual Studio x64
developer prompt: rc, cl and mt on the PATH), then checks that it runs HandDeck's Python.

HandDeck.exe is pythonw.exe under HandDeck's own name and icon (see handdeck.c): its version information says
HandDeck, and it carries pythonw.exe's own manifest, so it behaves exactly the same.
"""
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
STAGE = os.path.join(REPO, "build", "stage")
OUT = os.path.join(REPO, "build", "launcher")
EXE = os.path.join(STAGE, "py", "HandDeck.exe")

RC = r'''#include <winver.h>
1 ICON "%(icon)s"
VS_VERSION_INFO VERSIONINFO
 FILEVERSION %(v4)s
 PRODUCTVERSION %(v4)s
 FILEFLAGSMASK 0x3fL
 FILEFLAGS 0x0L
 FILEOS VOS_NT_WINDOWS32
 FILETYPE VFT_APP
 FILESUBTYPE 0x0L
BEGIN
  BLOCK "StringFileInfo"
  BEGIN
    BLOCK "040904b0"
    BEGIN
      VALUE "CompanyName", "ShoGy-HR"
      VALUE "FileDescription", "HandDeck"
      VALUE "FileVersion", "%(v)s"
      VALUE "InternalName", "HandDeck"
      VALUE "LegalCopyright", "HandDeck by ShoGy-HR, GPL-3.0. Unofficial Star Citizen fan tool."
      VALUE "OriginalFilename", "HandDeck.exe"
      VALUE "ProductName", "HandDeck"
      VALUE "ProductVersion", "%(v)s"
    END
  END
  BLOCK "VarFileInfo"
  BEGIN
    VALUE "Translation", 0x409, 1200
  END
END
'''

# used only if pythonw.exe's own manifest can't be read: the same settings
MANIFEST = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<assembly xmlns="urn:schemas-microsoft-com:asm.v1" manifestVersion="1.0">
  <trustInfo xmlns="urn:schemas-microsoft-com:asm.v3"><security><requestedPrivileges>
    <requestedExecutionLevel level="asInvoker" uiAccess="false"/></requestedPrivileges></security></trustInfo>
  <compatibility xmlns="urn:schemas-microsoft-com:compatibility.v1"><application>
    <supportedOS Id="{35138b9a-5d96-4fbd-8e2d-a2440225f93a}"/><supportedOS Id="{4a2f28e3-53b9-4441-ba9c-d69d4a4a6e38}"/>
    <supportedOS Id="{1f676c76-80e1-4239-95bb-83d0f6d0da78}"/><supportedOS Id="{8e0f7a12-bfb3-4fe8-b9a5-48fd50a15a9a}"/>
  </application></compatibility>
  <application xmlns="urn:schemas-microsoft-com:asm.v3"><windowsSettings>
    <longPathAware xmlns="http://schemas.microsoft.com/SMI/2016/WindowsSettings">true</longPathAware>
  </windowsSettings></application>
</assembly>
'''


def run(*cmd):
    print(">", " ".join(cmd), flush=True)
    subprocess.check_call(list(cmd))


def main():
    main_py = os.path.join(STAGE, "app", "handdeck", "main.py")
    v = re.search(r'^VERSION = "([^"]+)"', open(main_py, encoding="utf-8").read(), re.M).group(1)
    nums = [int(x) for x in v.split("-")[0].split(".")] + [0, 0, 0]     # a test build 1.2.3-test.4: 1,2,3,0
    os.makedirs(OUT, exist_ok=True)
    rc = os.path.join(OUT, "handdeck.rc")
    with open(rc, "w", encoding="ascii") as f:
        f.write(RC % {"icon": os.path.join(STAGE, "handdeck.ico").replace("\\", "\\\\"),
                      "v4": ",".join(str(x) for x in nums[:4]), "v": v})
    res = os.path.join(OUT, "handdeck.res")
    run("rc", "/nologo", "/fo", res, rc)
    run("cl", "/nologo", "/O1", "/W4", "/MT", "/DUNICODE", "/D_UNICODE", os.path.join(HERE, "handdeck.c"),
        "/Fo" + OUT + "\\", "/Fe" + EXE, "/link", "/SUBSYSTEM:WINDOWS", "/MANIFEST:NO", res, "shell32.lib", "user32.lib")
    man = os.path.join(OUT, "python.manifest")
    try:
        run("mt", "-nologo", "-inputresource:%s;#1" % os.path.join(STAGE, "py", "pythonw.exe"), "-out:" + man)
    except subprocess.CalledProcessError:
        with open(man, "w", encoding="utf-8") as f:
            f.write(MANIFEST)
        print("pythonw.exe's manifest not readable: HandDeck.exe gets the same settings written out")
    run("mt", "-nologo", "-manifest", man, "-outputresource:%s;#1" % EXE)
    # does it run HandDeck's Python, with HandDeck importable, under its own name?
    check = os.path.join(OUT, "check.txt")
    if os.path.exists(check):
        os.remove(check)
    code = ("import sys, handdeck.main, handdeck.desktop, handdeck.phone; "
            "open(r'%s', 'w').write(sys.executable + '|' + sys.version)" % check)
    subprocess.run([EXE, "-c", code], timeout=120, check=False)
    got = open(check).read() if os.path.exists(check) else ""
    print("HandDeck.exe runs:", got)
    if not got.lower().split("|")[0].endswith("handdeck.exe"):
        sys.exit("HandDeck.exe did not run HandDeck's Python")


if __name__ == "__main__":
    main()
