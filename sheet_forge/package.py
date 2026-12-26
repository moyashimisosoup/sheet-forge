"""Whether Windows started this program from an installed MSIX package (Microsoft Store)."""
import ctypes
import os

NO_PACKAGE = 15700  # APPMODEL_ERROR_NO_PACKAGE


def packaged():
    """The Store signs, installs and updates a package, so the app's own update paths stay out of it."""
    if os.name != "nt":
        return False
    length = ctypes.c_uint32(0)
    return ctypes.WinDLL("kernel32").GetCurrentPackageFullName(ctypes.byref(length), None) != NO_PACKAGE
