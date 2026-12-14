# © 2025-2026 Kevin G. Schlosser

"""
Windows credential-store cleanup.

Removes database credentials that earlier versions of the application left in
the Windows Credential Manager. Nothing in the application calls it any more.
"""

import keyring
from win32ctypes.pywin32.win32cred import CredEnumerate


def run() -> None:
    """
    Delete cached database credentials from the Windows credential store.

    Every stored credential whose user name is ``db_type`` or ``sqlite_path`` is
    deleted through ``keyring``.
    """

    res = CredEnumerate()

    for item in res:
        if item['UserName'] in ('db_type', 'sqlite_path'):
            service = item['TargetName'].split('@', 1)[-1]
            username = item['UserName']
            keyring.delete_password(service, username)
