#!/usr/bin/env python3
"""Point the GitHub App webhook at the API and register its current installations."""

import base64
import hashlib
import hmac
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid

GITHUB = os.environ.get("GITHUB_API", "https://api.github.com")
APP_ID = os.environ["GITHUB_APP_ID"]
PEM = os.environ["GITHUB_APP_PEM"]


def call(method: str, url: str, headers: dict, body: bytes | None = None) -> dict | list:
    req = urllib.request.Request(  # noqa: S310
        url, data=body, method=method, headers={"Content-Type": "application/json", **headers}
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:  # noqa: S310
            return json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as exc:
        sys.exit(f"{method} {url} -> {exc.code}: {exc.read().decode(errors='replace')[:300]}")


def app_jwt() -> str:
    def b64(raw: bytes) -> str:
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()

    now = int(time.time())
    claims = {"iat": now - 60, "exp": now + 540, "iss": APP_ID}
    unsigned = f"{b64(json.dumps({'alg': 'RS256', 'typ': 'JWT'}).encode())}.{b64(json.dumps(claims).encode())}"
    signature = subprocess.run(  # noqa: S603
        ["openssl", "dgst", "-sha256", "-sign", PEM],  # noqa: S607
        input=unsigned.encode(),
        capture_output=True,
        check=True,
    ).stdout
    return f"{unsigned}.{b64(signature)}"


def github(method: str, path: str, token: str, body: dict | None = None) -> dict | list:
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
    return call(method, f"{GITHUB}{path}", headers, json.dumps(body).encode() if body is not None else None)


def installation_repos(installation_id: int, jwt: str) -> list[dict]:
    token = github("POST", f"/app/installations/{installation_id}/access_tokens", jwt)["token"]
    repos: list[dict] = []
    page = 1
    while batch := github("GET", f"/installation/repositories?per_page=100&page={page}", token)["repositories"]:
        repos += [{k: r[k] for k in ("id", "full_name", "default_branch")} for r in batch]
        page += 1
    return repos


def main() -> None:
    app = github("GET", "/app", app_jwt())
    print(f"  app: {app['slug']} (id {app['id']})")
    if "pull_request" not in app["events"]:
        sys.exit("The App is not subscribed to pull_request events: enable it in the App settings.")
    if "--check" in sys.argv:
        return

    secret = os.environ["GITHUB_WEBHOOK_SECRET"]
    webhook = f"{os.environ['API_URL']}/api/v1/webhooks/github"
    github(
        "PATCH",
        "/app/hook/config",
        app_jwt(),
        {"url": webhook, "content_type": "json", "insecure_ssl": "0", "secret": secret},
    )
    print(f"  webhook: {webhook}")

    # A new database has no organizations, and the analyzer drops PRs from unknown
    # installations. GitHub sends installation.created only once, so replay it.
    for inst in github("GET", "/app/installations?per_page=100", app_jwt()):
        if inst.get("suspended_at"):
            continue
        repos = installation_repos(inst["id"], app_jwt())
        body = json.dumps(
            {
                "action": "created",
                "installation": {"id": inst["id"], "account": inst["account"]},
                "repositories": repos,
            }
        ).encode()
        call(
            "POST",
            webhook,
            {
                "X-GitHub-Event": "installation",
                "X-GitHub-Delivery": str(uuid.uuid4()),
                "X-Hub-Signature-256": "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest(),
            },
            body,
        )
        print(f"  registered: {inst['account']['login']} ({len(repos)} repos)")


if __name__ == "__main__":
    main()
