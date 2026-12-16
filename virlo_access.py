"""Use a Virlo team key without putting it in project files or command arguments."""
import argparse
import http.client
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from uuid import uuid4

import tracker

SERVICE = "ai.virlo.roblox-research-desk"
# Preserve the account label for existing Keychain installations.
ACCOUNT = "weekly-market-research"
SECURITY = "/usr/bin/security"
LEDGER = Path(__file__).resolve().parent / ".desk" / "virlo"
STAGES = {"formats", "topics", "subject", "social", "bundle", "culture"}


def valid_stage(stage):
    return isinstance(stage, str) and (stage in STAGES or bool(re.fullmatch(r"check[1-9][0-9]*", stage)))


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
        data = json.loads(r.read(65536))["data"]
        n = data["credits_remaining"]
        if type(n) is not int or n < 0:
            raise ValueError("Unexpected balance format")
        result = {"verified": True, "credits_remaining": n}
        refill = data.get("auto_top_up")
        if isinstance(refill, dict) and type(refill.get("enabled")) is bool:
            result["auto_top_up"] = refill["enabled"]
        return result
    finally:
        conn.close()


def reserve(key, stage, credits, *, run_id=None):
    """Record a batch once per manual run. A standalone invocation gets its own ID."""
    if run_id is None:
        run_id = uuid4().hex
    if (not isinstance(run_id, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,95}", run_id)
            or "virlo_tkn_" in run_id.lower() or run_id == key
            or not valid_stage(stage)
            or type(credits) is not int or credits < 1):
        return "Invalid Virlo run ID, stage or batch cost."
    if tracker.RUN_ID.fullmatch(run_id):
        try:
            study = tracker.read(LEDGER.parent, run_id)
        except KeyError:
            study = {}  # A standalone reservation.
        except (ValueError, OSError):
            return "Cannot verify the research workflow. No paid request sent."
        if study.get("workflow") == tracker.WORKFLOW and stage.startswith("check"):
            try:
                if study.get("finished"):
                    return "This study is closed."
                tracker.verify_lock(LEDGER.parent, study)
            except (TypeError, ValueError, OSError, KeyError):
                return "Missing or changed Roblox ranking. No paid request sent."
        elif study.get("workflow") in (tracker.WORKFLOW, "manual-culture-v11", "manual-culture-v10", "manual-culture-v9", "manual-culture-v8"):
            return "Use culture.py for this short-form study."
    try:
        account = balance(key)
        if account.get("verified") is not True or type(account.get("credits_remaining")) is not int:
            return "Cannot verify prepaid Virlo balance. Use free sources."
        if account.get("auto_top_up") is not False:
            return "Cannot verify automatic refills are off. Use free sources."
        if account["credits_remaining"] < credits:
            return "Insufficient prepaid Virlo credits. Use free sources."
        path = LEDGER / "manual" / f"{run_id}.json"
        with tracker.lock(path.with_suffix(".lock")):
            used = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
            if not isinstance(used, dict) or any(
                    not valid_stage(k) or type(v) is not int or v <= 0
                    for k, v in used.items()):
                raise ValueError()
            if (stage in used or ("bundle" in used and stage in {"formats", "social"})
                    or (stage == "bundle" and {"formats", "social"}.intersection(used))):
                return "This Virlo stage is already reserved for this run. No paid retries."
            used[stage] = credits
            tracker.atomic_write(path, json.dumps(used))
    except (OSError, http.client.HTTPException, ValueError, TypeError, KeyError, AttributeError):
        return "Cannot verify Virlo balance or run ledger. No paid requests sent."
    return None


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
