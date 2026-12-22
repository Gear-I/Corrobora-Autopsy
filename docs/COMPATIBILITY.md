# Compatibility

"Tested" means it was run on synthetic files with the expected results. Everything else is
**untested**, which does not mean that it fails.

## Autopsy

| Autopsy | System | Status |
|---|---|---|
| 4.23.1 | Windows 11 x64 | Tested in command-line mode. In the Autopsy window, run once with no file to read |
| 4.23.1 | Linux x64 | Untested |
| Other releases | Any | Untested |
| Any | macOS | No engine is built. The module refuses to start |
| Any | ARM64 | No engine is built. The module refuses to start |

Multi-user cases (PostgreSQL) are untested. All tests used a single-user case.

## Processing engine

| System | Status |
|---|---|
| Windows 11 x64 | Native engine tested |
| Kali Linux x64 under WSL 2 | Native engine tested, without Autopsy |
| Other Linux distributions | Untested. The system must be at least as new as the one the engine was built on |

Development needs Python 3.11 or later. The tests were run with 3.12 on Windows and 3.14 on Linux.

## Data sources

The plugin reads files through Autopsy, so the image format is Autopsy's concern. Only these were
tried with this plugin:

| Data source | Status |
|---|---|
| Logical files | Tested |
| Raw image (`.dd`) with an ext4 file system | Tested |
| E01 | Opened, and the module finished. **No file has been read from one yet** |
| VHD, VHDX, VMDK | Untested |
| NTFS, FAT, exFAT, APFS and other file systems | Untested. The E01 held NTFS and FAT32, but no file the plugin reads |
| Local disks | Untested |

How each check was done: `docs/VALIDATION.md` in the repository.
