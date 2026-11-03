"""Unit tests for auto-start service installation and uninstallation (P5-T2)."""

import sys

from architect.daemon.autostart import (
    get_linux_service_path,
    get_macos_plist_path,
    get_startup_cmd_path,
    install_service,
    is_service_installed,
    uninstall_service,
)


def test_autostart_install_and_uninstall_lifecycle():
    # 1. Clean uninstall before testing
    uninstall_service()
    assert is_service_installed() is False

    # 2. Install
    ok, msg = install_service()
    assert ok is True
    assert "installed successfully" in msg.lower() or "installed" in msg.lower()
    assert is_service_installed() is True

    # 3. Idempotent install
    ok_again, _ = install_service()
    assert ok_again is True

    # 4. Uninstall
    un_ok, un_msg = uninstall_service()
    assert un_ok is True
    assert "uninstalled" in un_msg.lower()
    assert is_service_installed() is False

    # 5. Verify zero leftover files/services
    if sys.platform == "win32":
        assert not get_startup_cmd_path().is_file()
    elif sys.platform == "darwin":
        assert not get_macos_plist_path().is_file()
    else:
        assert not get_linux_service_path().is_file()

    # 6. Idempotent uninstall
    un_again, _ = uninstall_service()
    assert un_again is True
