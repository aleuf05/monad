"""Install the operator's short-lived inference credential without its refresh token.

Run as root. The worker cannot read the operator profile and cannot renew this
credential. A newer operator login can be copied without restarting the service.
"""
import argparse
import base64
import json
import os
from pathlib import Path
import grp
import tempfile
import time

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--source", type=Path, required=True)
args = parser.parse_args()
if os.getuid() != 0:
    parser.error("run as root")
auth = json.loads(args.source.read_text())
if auth["auth_mode"] != "chatgpt":
    parser.error("expected an operator's Codex ChatGPT login")
tokens = auth["tokens"]
payload = tokens["access_token"].split(".")[1]
expiry = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))["exp"]
if expiry < time.time() + 60:
    parser.error("source access token is expired or about to expire")
auth["tokens"]["refresh_token"] = ""
auth["OPENAI_API_KEY"] = None
worker_group = grp.getgrnam("sketchwright").gr_gid
target = Path("/etc/sketchwright/credential/auth.json")
with tempfile.NamedTemporaryFile(mode="w", dir=target.parent, delete=False) as file:
    json.dump(auth, file)
    os.fchown(file.fileno(), 0, worker_group)
    os.fchmod(file.fileno(), 0o640)
os.replace(file.name, target)
print(time.strftime("Foundry inference access is provisioned through %Y-%m-%d %H:%M UTC.", time.gmtime(expiry)))
