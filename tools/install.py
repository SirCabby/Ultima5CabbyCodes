#!/usr/bin/env python3
"""Install the editor into a folder where it is ready to run.

usage: python3 tools/install.py DEST          (or: make install)

Copies the project - without git metadata, local config or build output - to
DEST, then checks that every installed file matches the source, permissions
included: u5editor.py must stay executable to start with a double-click. The
usual DEST is a folder inside the game's save folder (e.g. .../Ultima 5/
cloud_saves/u5-save-editor), where the editor finds the save and game files by
itself. Files that exist only in DEST are left alone.

The folder DEST goes into must exist already: the editor never makes the game's
save folder itself (with GOG, the game's setup makes cloud_saves the first time
the game runs).
"""

import filecmp
import os
import shutil
import stat
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SKIP_DIRS = {".git", "__pycache__", "build", "dist", ".claude", ".idea", ".vscode"}
SKIP_FILES = {"config.mk"}
SKIP_SUFFIXES = (".pyc", ".pyo", ".spec")


def files_to_install():
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for name in sorted(filenames):
            if name in SKIP_FILES or name.endswith(SKIP_SUFFIXES) or name.startswith(".git"):
                continue
            yield os.path.relpath(os.path.join(dirpath, name), ROOT)


def same(src, dst):
    """dst has src's bytes and src's permissions."""
    return (os.path.isfile(dst) and filecmp.cmp(src, dst, shallow=False)
            and stat.S_IMODE(os.stat(src).st_mode) == stat.S_IMODE(os.stat(dst).st_mode))


def main():
    if len(sys.argv) != 2 or not sys.argv[1].strip():
        sys.exit(__doc__)
    dest = os.path.abspath(sys.argv[1])
    if dest == ROOT or dest.startswith(ROOT + os.sep):
        sys.exit(f"refusing to install into the project itself ({dest})")
    parent = os.path.dirname(dest)
    if not os.path.isdir(parent):
        sys.exit(f"{parent} does not exist yet. If it is the game's save folder, start the game once "
                 "so that it is made, then install again.")
    files = list(files_to_install())
    updated = 0
    for rel in files:
        src, dst = os.path.join(ROOT, rel), os.path.join(dest, rel)
        if same(src, dst):
            continue
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(src, dst)          # bytes, permissions and time
        updated += 1
    bad = [rel for rel in files if not same(os.path.join(ROOT, rel), os.path.join(dest, rel))]
    if bad:
        sys.exit("install check FAILED, these files differ: " + ", ".join(bad))
    print(f"installed to {dest}\n{updated} file(s) updated; all {len(files)} installed files match the source")


if __name__ == "__main__":
    main()
