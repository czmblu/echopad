#!/usr/bin/env python3
"""EchoPad: avvia il server. Il codice e' nel pacchetto echopadlib/ accanto a questo file."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from echopadlib.server import main  # noqa: E402

if __name__ == "__main__":
    main()
