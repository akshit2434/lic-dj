"""LICDJ: an AI DJ that mixes your own songs live."""
import os
import sys

if sys.platform == "win32":     # where the msvc-runtime package puts Microsoft's C++ libraries
    os.add_dll_directory(sys.prefix)
