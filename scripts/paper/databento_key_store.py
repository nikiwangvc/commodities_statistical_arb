"""User-scoped Windows storage for the paper top-up credential."""

import os
from pathlib import Path
import subprocess
import warnings
from getpass import GetPassWarning, getpass

SERVICE = "p010-databento"
ACCOUNT = "paper-topup"
POWERSHELL = r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe"


def windows_vault():
    try:
        from keyring.backends.Windows import WinVaultKeyring
    except ImportError:
        return None
    return WinVaultKeyring()


def validated(key):
    if not key or not key.startswith("db-") or any(char.isspace() for char in key):
        raise ValueError("Missing or invalid Databento key in the Windows store")
    return key


def read_key():
    path = Path(os.environ["APPDATA"]) / "p010" / "databento.dpapi"
    if path.is_file():
        code = """
$ErrorActionPreference = 'Stop'
$path = Join-Path $env:APPDATA 'p010/databento.dpapi'
$secret = (Get-Content -Raw -LiteralPath $path).Trim() | ConvertTo-SecureString
$pointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secret)
try { [Console]::Write([Runtime.InteropServices.Marshal]::PtrToStringBSTR($pointer)) }
finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($pointer); $secret.Dispose() }
"""
        result = subprocess.run([POWERSHELL, "-NoProfile", "-NonInteractive", "-Command", code],
                                capture_output=True, text=True, timeout=15)
        if result.returncode:
            raise ValueError("Could not decrypt the Databento key for this Windows user")
        return validated(result.stdout)
    vault = windows_vault()
    return validated(vault.get_password(SERVICE, ACCOUNT) if vault else None)


def store_in_vault():
    with warnings.catch_warnings():
        warnings.simplefilter("error", GetPassWarning)
        key = validated(getpass("Databento API key: ").strip())
    windows_vault().set_password(SERVICE, ACCOUNT, key)
