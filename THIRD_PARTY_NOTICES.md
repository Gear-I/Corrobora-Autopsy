# Third-party notices

The source code in this repository contains no third-party code.

## Included in the release packages

| Component | Licence | Notes |
|---|---|---|
| Python runtime and standard library | PSF License Version 2 and others | Full text in `PYTHON_LICENSE.txt` in each package |
| PyInstaller bootloader | GPL 2.0 or later, with an exception | The exception allows distributing bundled programs under any licence. See <https://pyinstaller.org/en/stable/license.html> |
| Microsoft C runtime (Windows package) | Microsoft software licence terms | `VCRUNTIME140.dll`, `ucrtbase.dll`, `api-ms-win-*.dll` |
| zlib, zstd, expat (Linux package) | zlib, BSD-3-Clause, MIT | Shared libraries copied from the build system |

**To do before the first public release:** check that the Microsoft runtime files may be
redistributed as they are packaged, and add the licence texts of the Linux libraries.

## Used for development only, not distributed

pytest, jsonschema, Ruff, pip-audit, PyInstaller.

## Used as references, not copied

Autopsy (Apache-2.0), The Sleuth Kit (several licences), Autopsy-Plugins by Mark McKinnon (no
licence for the whole repository; terms are stated per plugin), autopsy_addon_modules.

Corrobora is MIT-licensed. Code taken from it in a later phase needs its copyright notice here.
