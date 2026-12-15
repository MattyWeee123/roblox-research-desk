"""Use a Virlo team key without putting it in project files or command arguments."""
import argparse
import http.client
import json
import os
import re
import subprocess
import sys

SERVICE = "ai.virlo.roblox-research-desk"
ACCOUNT = "weekly-market-research"
SECURITY = "/usr/bin/security"


def from_keychain():
    if sys.platform != "darwin":
        return ""
    try:
        p = subprocess.run([SECURITY, "find-generic-password", "-a", ACCOUNT,
                            "-s", SERVICE, "-w"], capture_output=True, timeout=15)
        return p.stdout.decode("ascii").strip() if p.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return ""


def credential():
    return os.environ.get("VIRLO_API_KEY", "").strip() or from_keychain()


def balance(key):
    """Free endpoint only. No redirects, response dumps or automatic retries."""
    conn = http.client.HTTPSConnection("api.virlo.ai", timeout=20)
    try:
        conn.request("GET", "/v1/account/balance", headers={"Authorization": "Bearer " + key})
        r = conn.getresponse()
        if r.status != 200:
            return {"verified": False, "http_status": r.status}
        n = json.loads(r.read(65536))["data"]["credits_remaining"]
        if type(n) is not int or n < 0:
            raise ValueError("Unexpected balance format")
        return {"verified": True, "credits_remaining": n}
    finally:
        conn.close()


def save_new(key):
    # Only accept a single token. Hex on stdin keeps it out of argv and shell history.
    if sys.platform != "darwin" or not re.fullmatch(r"virlo_tkn_[!-~]{8,480}", key):
        return False
    command = (f"add-generic-password -a {ACCOUNT} -s {SERVICE} "
               f"-X {key.encode('ascii').hex()}\n")
    p = subprocess.run([SECURITY, "-i"], input=command.encode("ascii"),
                       capture_output=True, timeout=20)
    return p.returncode == 0 and from_keychain() == key


def run(action):
    if action == "check":
        key = credential()
        return balance(key) if key else {"verified": False, "error": "Virlo key unavailable"}
    if sys.platform != "darwin":
        return {"verified": False, "error": "Keychain setup needs macOS"}
    if os.environ.get("VIRLO_API_KEY", "").strip() or from_keychain():
        return {"verified": False, "error": "A key is already configured. Use check."}
    key = subprocess.check_output(["/usr/bin/pbpaste"], timeout=5,
                                  stderr=subprocess.DEVNULL).strip()
    if not re.fullmatch(rb"virlo_tkn_[!-~]{8,480}", key):
        return {"verified": False, "error": "Copy the newly issued Virlo key first"}
    token = key.decode("ascii")
    result = balance(token)
    if result["verified"]:
        result["saved"] = save_new(token)
        if result["saved"] and subprocess.check_output(
                ["/usr/bin/pbpaste"], timeout=5, stderr=subprocess.DEVNULL).strip() == key:
            subprocess.run(["/usr/bin/pbcopy"], input=b"", capture_output=True, timeout=5)
    return result


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("check", "import-clipboard"))
    args = cli.parse_args(argv)
    try:
        result = run(args.action)
    except (OSError, subprocess.SubprocessError, http.client.HTTPException,
            ValueError, TypeError, KeyError):
        result = {"verified": False, "error": "Virlo connection or credential check failed"}
    print(json.dumps(result))
    return 0 if result["verified"] and result.get("saved", True) else 1


if __name__ == "__main__":
    raise SystemExit(main())
