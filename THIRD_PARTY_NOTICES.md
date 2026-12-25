# Third-party notices

The source code in this repository contains no third-party code. `licenses/` holds licence texts for the
packages.

## Included in the release packages

| Component | Licence | Notes |
|---|---|---|
| Python runtime and standard library | PSF License Version 2 and others | Full text in `PYTHON_LICENSE.txt` in each package. Software included in Python: `PYTHON_INCLUDED_SOFTWARE.txt` |
| PyInstaller bootloader | GPL 2.0 or later, with an exception | The exception allows distributing bundled programs under any licence. See <https://pyinstaller.org/en/stable/license.html> |
| PyInstaller runtime hook `pyi_rth_inspect` | Apache-2.0 | Same licence text as `LICENSE` |
| Microsoft C runtime (Windows package) | Microsoft software licence terms | `VCRUNTIME140.dll`, taken unchanged from the Python installation. `PYTHON_LICENSE.txt` has the conditions, under *Additional Conditions for this Windows binary build* |
| zlib, zstd, expat (Linux package) | zlib, BSD-3-Clause, MIT | Shared libraries copied from the build system |

The Windows package does not include the Universal C Runtime (`ucrtbase.dll`, `api-ms-win-*.dll`). It is
[part of Windows 10 and later](https://learn.microsoft.com/en-us/cpp/windows/universal-crt-deployment).

**To do before a Linux package is published:** add the licence texts of its libraries.

## Used for development only, not distributed

pytest, jsonschema, Ruff, pip-audit, PyInstaller.

## Used as references, not copied

Autopsy (Apache-2.0), The Sleuth Kit (several licences), Autopsy-Plugins by Mark McKinnon (no
licence for the whole repository; terms are stated per plugin), autopsy_addon_modules.

Corrobora is MIT-licensed. Code taken from it in a later phase needs its copyright notice here.
