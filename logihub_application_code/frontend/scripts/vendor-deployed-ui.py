"""Reproduce the deployed UI runtime locally, verifying the original SRI hashes."""
import base64
import hashlib
import json
import urllib.request
from pathlib import Path

SOURCES = [
    ("react-18.3.1.development.js", "https://unpkg.com/react@18.3.1/umd/react.development.js", "sha384-hD6/rw4ppMLGNu3tX5cjIb+uRZ7UkRJ6BPkLpg4hAu/6onKUg4lLsHAs9EBPT82L"),
    ("react-dom-18.3.1.development.js", "https://unpkg.com/react-dom@18.3.1/umd/react-dom.development.js", "sha384-u6aeetuaXnQ38mYT8rp6sbXaQe3NL9t+IBXmnYxwkUI2Hw4bsp2Wvmx4yRQF1uAm"),
    ("babel-7.29.0.min.js", "https://unpkg.com/@babel/standalone@7.29.0/babel.min.js", "sha384-m08KidiNqLdpJqLq95G/LEi8Qvjl/xUYll3QILypMoQ65QorJ9Lvtp2RXYGBFj1y"),
]


def main():
    directory = Path(__file__).resolve().parents[1] / "public" / "vendor"
    directory.mkdir(parents=True, exist_ok=True)
    records = []
    for name, url, expected in SOURCES:
        with urllib.request.urlopen(url, timeout=45) as response:
            body = response.read(8_000_000)
        sri = "sha384-" + base64.b64encode(hashlib.sha384(body).digest()).decode()
        if sri != expected:
            raise ValueError(f"Original deployed integrity check failed for {name}")
        (directory / name).write_bytes(body)
        records.append({"name": name, "source": url, "integrity": sri, "bytes": len(body)})
    (directory / "runtime-manifest.json").write_text(json.dumps(records, indent=2) + "\n", encoding="utf-8")
    print("Vendored", len(records), "runtime dependencies with verified upstream integrity")


if __name__ == "__main__":
    main()
