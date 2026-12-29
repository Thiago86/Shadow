#!/usr/bin/env python3
"""
Builds native/perf into <apktool dir>/lib/arm64-v8a/libsnperf.so.

    python3 build_perf.py <apktool dir>
"""

import os
import subprocess
import sys
import tempfile

from pacing import NATIVE, tool

FLAGS = ['--target=aarch64-linux-android29', '-march=armv8.2-a+rcpc', '-O2', '-fPIC', '-ffreestanding', '-fno-builtin',
         '-fno-stack-protector', '-fno-unwind-tables', '-fno-asynchronous-unwind-tables',
         '-fvisibility=default', '-Wall', '-Wextra']


def main(folder):
    source = os.path.join(NATIVE, 'perf')
    out = os.path.join(folder, 'lib', 'arm64-v8a', 'libsnperf.so')
    clang, link = tool('clang'), tool('ld.lld')
    with tempfile.TemporaryDirectory() as work:
        code, stubs, libc = (os.path.join(work, name) for name in ('perf.o', 'stubs.o', 'libc.so'))
        subprocess.run([clang, *FLAGS, '-c', os.path.join(source, 'perf.c'), '-o', code], check=True)
        subprocess.run([clang, *FLAGS, '-c', os.path.join(source, 'stubs.c'), '-o', stubs], check=True)
        libraries = []
        for name in ('libc.so', 'liblog.so', 'libdl.so'):
            libraries.append(os.path.join(work, name))
            subprocess.run([link, '-shared', '-soname', name, stubs, '-o', libraries[-1]], check=True)
        subprocess.run([link, '-shared', '-soname', 'libsnperf.so', '-z', 'max-page-size=16384',
                        '-z', 'defs', '--hash-style=both', '--build-id=none', '-s', code,
                        '--no-as-needed', *libraries, '-o', out], check=True)
    print(f'{out}: {os.path.getsize(out)} bytes')


main(sys.argv[1])
