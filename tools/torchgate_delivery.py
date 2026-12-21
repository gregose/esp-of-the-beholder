# SPDX-License-Identifier: GPL-3.0-or-later
"""Select a Pages staging directory on main, never on PRs or in the browser."""
import http.client
import json
import os
import re
from pathlib import Path

REPO = "gregose/esp-of-the-beholder"
API = f"/repos/{REPO}"


def read(host, path, token=None):
    headers = {"User-Agent": "torchgate-ci"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    connection = http.client.HTTPSConnection(host, timeout=20)
    try:
        connection.request("GET", path, headers=headers)
        response = connection.getresponse()
        if response.status != 200:
            raise ValueError(f"{host}{path}: expected 200, got {response.status}")
        return response.read()
    finally:
        connection.close()


def select(event, revision, enabled, token):
    if (event.get("ref") != "refs/heads/main" or event.get("after") != revision
            or not re.fullmatch("[a-f0-9]{40}", revision) or not token
            or event["repository"]["full_name"] != REPO):
        raise ValueError("Expected the source repository's main push")
    live = json.loads(read("api.github.com", API, token))
    private = event["repository"]["private"]
    if (not isinstance(private, bool) or live["private"] is not private
            or live["visibility"] != ("private" if private else "public") or live["full_name"] != REPO):
        raise ValueError("Repository visibility changed or unknown; do not upload")
    head = json.loads(read("api.github.com", API + "/branches/main", token))
    if head["commit"]["sha"] != revision or head["protected"] is not True:
        return private, ""
    if private or not enabled:
        return private, "guide"

    # Use a fresh, anonymous connection per request, without redirect following.
    commit = json.loads(read("api.github.com", API + "/commits/" + revision))
    if commit["sha"] != revision:
        raise ValueError("Corresponding commit is not public")
    for name in ("tools/build.sh", "docs/build.md", "THIRD_PARTY_NOTICES.md",
                 "third_party/scummvm/COPYING", "third_party/scummvm/engines/kyra/engine/eobcommon.cpp"):
        if read("raw.githubusercontent.com", f"/{REPO}/{revision}/{name}") != Path(name).read_bytes():
            raise ValueError(f"Matching public source unavailable: {name}")
    return False, "installer"


if __name__ == "__main__":
    private, site = select(json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_bytes()),
                           os.environ["GITHUB_SHA"], os.environ["PUBLIC_FIRMWARE"] == "true",
                           os.environ["REPO_TOKEN"])
    if not site:
        print("::warning::Pages skipped: main is unprotected or this revision has been superseded.")
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        print(f"private={str(private).lower()}\nsite={site}", file=output)
