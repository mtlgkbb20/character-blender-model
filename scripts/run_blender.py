#!/usr/bin/env python3
"""Find Blender and run blender_build.py headless (stdlib only, free).

    python3 run_blender.py --dir turnarounds/ember-knight [--rig] [--no-render] [--engine eevee]
    python3 run_blender.py --check          # only report which Blender was found
    python3 run_blender.py --showcase --dir turnarounds/ember-knight   # 10 s video of the finished model

Blender lookup order: BLENDER_PATH env var, `blender` on PATH, the usual install folders
on Windows / macOS / Linux (Steam, snap, flatpak). As a last resort a Python that can
`import bpy` (pip install bpy) is used: set BPY_PYTHON to its path.
"""
import glob
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE / 'blender_build.py'
SHOWCASE = HERE / 'blender_showcase.py'


def _version_key(p):
    import re
    nums = re.findall(r'(\d+)\.(\d+)', p)
    return tuple(int(x) for x in nums[-1]) if nums else (0, 0)


def find_blender():
    env = os.environ.get('BLENDER_PATH')
    if env and Path(env).exists():
        return [env]
    w = shutil.which('blender')
    if w:
        return [w]
    system = platform.system()
    cands = []
    if system == 'Windows':
        for base in (os.environ.get('PROGRAMFILES', r'C:\Program Files'),
                     os.environ.get('PROGRAMFILES(X86)', r'C:\Program Files (x86)'),
                     os.path.join(os.environ.get('LOCALAPPDATA', ''), 'Programs')):
            cands += sorted(glob.glob(os.path.join(base, 'Blender Foundation', 'Blender*', 'blender.exe')),
                            key=_version_key, reverse=True)
            cands.append(os.path.join(base, 'Steam', 'steamapps', 'common', 'Blender', 'blender.exe'))
        cands += sorted(glob.glob(r'C:\Program Files\WindowsApps\BlenderFoundation.Blender*\Blender\blender.exe'),
                        key=_version_key, reverse=True)
    elif system == 'Darwin':
        cands += ['/Applications/Blender.app/Contents/MacOS/Blender',
                  os.path.expanduser('~/Applications/Blender.app/Contents/MacOS/Blender')]
        cands += sorted(glob.glob('/Applications/Blender*.app/Contents/MacOS/Blender'), key=_version_key, reverse=True)
    else:
        cands += ['/snap/bin/blender', '/usr/bin/blender', '/usr/local/bin/blender',
                  os.path.expanduser('~/.local/share/Steam/steamapps/common/Blender/blender')]
        cands += sorted(glob.glob(os.path.expanduser('~/blender*/blender')) + glob.glob('/opt/blender*/blender'),
                        key=_version_key, reverse=True)
        if shutil.which('flatpak'):
            r = subprocess.run(['flatpak', 'info', 'org.blender.Blender'], capture_output=True)
            if r.returncode == 0:
                return ['flatpak', 'run', 'org.blender.Blender']
    for c in cands:
        if c and Path(c).exists():
            return [c]
    return None


def main():
    args = sys.argv[1:]
    blender = find_blender()
    bpy_py = os.environ.get('BPY_PYTHON')
    if '--check' in args:
        if blender:
            out = subprocess.run(blender + ['--version'], capture_output=True, text=True)
            print('Blender:', ' '.join(blender))
            print((out.stdout or '').splitlines()[0] if out.stdout else '')
        elif bpy_py:
            print('Blender yok; bpy modulu kullanilacak:', bpy_py)
        else:
            print('Blender bulunamadi.')
            sys.exit(2)
        return
    script = BUILD
    if '--showcase' in args:
        args = [x for x in args if x != '--showcase']
        script = SHOWCASE
    if blender:
        cmd = blender + ['--background', '--factory-startup', '--python-exit-code', '1',
                         '--python', str(script), '--'] + args
    elif bpy_py:
        cmd = [bpy_py, str(script)] + args
    else:
        print('HATA: Blender bulunamadi.\n'
              '  - https://www.blender.org/download/ adresinden Blender 4.2 veya ustunu kur (ucretsiz), ya da\n'
              '  - BLENDER_PATH ortam degiskenini blender calistirilabilir dosyasinin yoluna ayarla.\n'
              '    Windows ornegi: C:\\Program Files\\Blender Foundation\\Blender 4.5\\blender.exe\n'
              '    macOS ornegi:   /Applications/Blender.app/Contents/MacOS/Blender')
        sys.exit(2)
    print('>', ' '.join(f'"{c}"' if ' ' in c else c for c in cmd), flush=True)
    r = subprocess.run(cmd)
    sys.exit(r.returncode)


if __name__ == '__main__':
    main()
