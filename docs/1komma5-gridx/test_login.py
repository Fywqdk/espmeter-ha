#!/usr/bin/env python3
"""Test 1KOMMA5° login on the old gridX platform and find your system ID.

Run on your own computer (Python 3.8+, no extra packages):

    python3 test_login.py din@email.dk

The password is asked for and not echoed. Nothing is stored.
"""

import getpass
import json
import sys
import urllib.error
import urllib.request

TOKEN_URL = "https://gridx.eu.auth0.com/oauth/token"
API = "https://api.gridx.de"
LOGIN = {
    "grant_type": "http://auth0.com/oauth/grant-type/password-realm",
    "audience": "my.gridx",
    "client_id": "CrqUiQt6VhwOgWHqkX40CgYNlhABF3dB",
    "scope": "email openid offline_access",
    "realm": "1komma5grad-authentication-db",
}


def call(url, data=None, token=None):
    headers = {"Accept": "application/json"}
    body = None
    if data is not None:
        body = json.dumps(data).encode()
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(url, data=body, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.status, json.loads(resp.read() or b"null")
    except urllib.error.HTTPError as err:
        return err.code, err.read().decode(errors="replace")


def main():
    user = sys.argv[1] if len(sys.argv) > 1 else input("E-mail: ")
    password = getpass.getpass("Adgangskode: ")

    status, token = call(TOKEN_URL, dict(LOGIN, username=user, password=password))
    if status != 200:
        print(f"Login fejlede (HTTP {status}): {token}")
        print("Er det samme e-mail/adgangskode som på my.1komma5.io?")
        sys.exit(1)
    print(f"Login OK. Token udløber om {token.get('expires_in')} sekunder.")

    for kind in ("id_token", "access_token"):
        bearer = token.get(kind)
        if not bearer:
            continue
        status, systems = call(API + "/systems", token=bearer)
        print(f"\nGET /systems med {kind}: HTTP {status}")
        if status != 200:
            continue
        for system in systems if isinstance(systems, list) else []:
            sid = system.get("id")
            print(f"  System-id: {sid}  navn: {system.get('name')}")
            status, live = call(f"{API}/systems/{sid}/live", token=bearer)
            print(f"  GET /systems/{sid}/live: HTTP {status}")
            print(json.dumps(live, indent=2, ensure_ascii=False)[:3000])
        print(f"\nBrug '{kind}' i Authorization-headeren (pakken bruger id_token som standard).")
        break


if __name__ == "__main__":
    main()
