# PythonAnywhere WSGI entry point.
# Web tab -> "WSGI configuration file" -> replace that file's whole content with this
# one, then edit the four values below. A free account needs no credit card.
#
# The same module is the entry point for any WSGI server:
#   gunicorn --bind 127.0.0.1:8765 server:application
# (run it from the "server" folder, with the CM_* variables set in the environment).
import os
import sys

PROJECT = "/home/YOURUSERNAME/claude-monitor/server"                   # folder that contains server.py
os.environ["CM_DATA_DIR"] = "/home/YOURUSERNAME/claude-monitor-data"   # persistent copy of status.json, outside the code folder
os.environ["CM_ALLOWED_HOSTS"] = "YOURUSERNAME.pythonanywhere.com"    # exact Host header, no scheme, no path
os.environ["CM_TOKEN"] = "PASTE-A-LONG-RANDOM-STRING-HERE"            # python3 -c "import secrets;print(secrets.token_urlsafe(32))"

if PROJECT not in sys.path:
    sys.path.insert(0, PROJECT)

from server import application  # noqa: E402,F401
