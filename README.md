# MTK Client 2.0

A PyQt5 desktop application for MediaTek device identification, diagnostics, and development. This repository is an independent application and protocol implementation; it is not the upstream `bkerler/mtkclient` project.

## Project status

This is an experimental development project. Device detection and parts of the interface are implemented, but several storage operations are not ready for real hardware. Do not treat the feature list or chipset database as proof that a device can be flashed or repaired.

The current protocol layer does not contain a verified Download Agent (DA) storage transport. Partition read, write, and format operations therefore deliberately fail closed. They must not be used on a real device until a compatible DA implementation, protocol response validation, and hardware test evidence are available.

## Current capabilities and limitations

| Area | Current status |
|---|---|
| USB device discovery | Implemented with platform-dependent limitations; not a guarantee of BROM communication |
| Basic BROM identification | Partial; unknown chip IDs remain unknown |
| Preloader identification | Partial; full preloader protocol is not implemented |
| Device information | Partial; values not read from the device must remain unknown |
| Scatter parsing | Implemented; parsing a scatter file does not validate firmware compatibility |
| ADB integration | Implemented in selected workflows; depends on platform ADB installation and device authorization |
| Partition read / backup | Not implemented; requires a verified DA storage transport |
| Partition write / flash | Not implemented; requires a verified DA storage transport |
| Partition format / erase | Not implemented; requires a verified DA storage transport |
| NVRAM access | Not implemented; no verified partition map or DA read flow |
| Memory testing | Not implemented; no hardware memory test is performed |
| FRP removal / bootloader unlock | Not provided as supported operations |
| Payload handling | Experimental; a file being present does not establish chipset compatibility or authorization |

## Chipset information

The chipset database is an identification aid, not a compatibility certification. A matching hardware code does not establish support for BROM commands, preloader communication, DA loading, storage access, or security authorization.

MT8518 (HW code `0x8518`) remains unsupported pending reproducible identification and protocol evidence. No register addresses, payload compatibility, or security-bypass capability should be inferred from neighboring chipsets.

## Installation

### Requirements

- Python 3.10 or newer
- Dependencies listed in `requirements.txt`
- Platform USB libraries and drivers appropriate to the operating system
- ADB only for workflows that explicitly use it

### Linux

```bash
git clone https://github.com/esooLsIeicuJehT/mtkclienttoo.git
cd mtkclienttoo
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python main.py
```

USB permissions may require a udev rule appropriate to your distribution. Review the rule before installing it. The application should not require disabling security software or stopping unrelated system services.

### Windows

1. Install Python 3.10 or newer.
2. Open PowerShell in the repository directory.
3. Create and activate a virtual environment:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python main.py
```

4. Install the appropriate MediaTek USB driver only when required by the connected device and operating mode.

### macOS

Install Python 3.10 or newer and the required libusb dependency using your package manager, then create a virtual environment and install `requirements.txt` as shown above. USB support varies by device and macOS release.

## Safety notes

- Confirm the exact device and hardware revision before any service operation.
- Keep an unmodified copy of original firmware and device-specific data.
- Never assume a scatter file belongs to a device because its platform name looks similar.
- Do not use unknown payloads, guessed memory addresses, or untrusted loaders.
- Stop if the application reports an unknown chipset, unsupported protocol, incomplete read, or failed validation.
- Use the manufacturer's account-recovery process for account locks and its documented bootloader-unlock process where available.

## Development and tests

Install development dependencies and run the automated tests:

```bash
python -m pip install -r requirements-dev.txt
python -m pytest
```

The automated tests check fail-closed protocol behavior and basic partition metadata. They do not replace testing against supported hardware. Hardware tests must be performed separately and documented with device model, hardware revision, chipset identifiers, protocol mode, operation tested, and result.

## Repository structure

```
core/       Device discovery, chipset data, protocol, parsing, and operation orchestration
ui/         PyQt5 application and tabs
utils/      Logging and platform setup helpers
tests/      Automated tests
main.py     Application entry point
```

## Disclaimer

This project is intended for lawful device diagnostics, development, and repair. Incorrect firmware or unsupported operations can permanently damage a device. Use only firmware and service packages intended for the exact device and authorized for your use.
