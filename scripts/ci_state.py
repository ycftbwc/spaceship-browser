#!/usr/bin/env python3
"""Transfer intermediate CI build state via chunked GitHub draft Release assets."""

import argparse
import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
CHUNK_BYTES = 1800 * 1024 * 1024  # 1800 MiB (< 2 GiB GitHub release asset limit)


def api_headers(token: str, content_type: str = "application/json") -> dict[str, str]:
    h = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "User-Agent": "spaceship-ci-state/1.0",
    }
    if content_type:
        h["Content-Type"] = content_type
    return h


def gh_json(method: str, url: str, token: str, body: dict | None = None) -> tuple[int, dict | list | None]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers=api_headers(token))
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            raw = resp.read()
            return resp.status, json.loads(raw) if raw else None
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", "replace")
        try:
            return exc.code, json.loads(raw)
        except Exception:
            return exc.code, {"message": raw}


def get_or_create_release(repo: str, tag: str, token: str, create: bool) -> dict | None:
    st, rel = gh_json("GET", f"https://api.github.com/repos/{repo}/releases/tags/{tag}", token)
    if st == 200 and isinstance(rel, dict):
        return rel
    # Draft releases may not resolve via /releases/tags/<tag>; scan recent releases.
    st, rels = gh_json("GET", f"https://api.github.com/repos/{repo}/releases?per_page=30", token)
    if st == 200 and isinstance(rels, list):
        for item in rels:
            if item.get("tag_name") == tag:
                return item
    if not create:
        return None
    st, created = gh_json(
        "POST",
        f"https://api.github.com/repos/{repo}/releases",
        token,
        {"tag_name": tag, "name": tag, "body": "Temporary CI build state (auto-deleted)", "draft": True},
    )
    if st not in (200, 201) or not isinstance(created, dict):
        raise RuntimeError(f"Failed creating draft release {tag}: HTTP {st} {created}")
    return created


def upload_asset(upload_url_tmpl: str, path: pathlib.Path, token: str) -> None:
    upload_base = upload_url_tmpl.split("{", 1)[0]
    url = f"{upload_base}?name={path.name}"
    size = path.stat().st_size
    for attempt in range(3):
        try:
            with open(path, "rb") as f:
                req = urllib.request.Request(
                    url,
                    data=f,
                    method="POST",
                    headers={
                        "Authorization": f"Bearer {token}",
                        "Accept": "application/vnd.github+json",
                        "Content-Type": "application/octet-stream",
                        "Content-Length": str(size),
                        "User-Agent": "spaceship-ci-state/1.0",
                    },
                )
                with urllib.request.urlopen(req, timeout=900) as resp:
                    if resp.status in (200, 201):
                        return
        except Exception as exc:
            if attempt == 2:
                raise
            print(f"Upload retry for {path.name}: {exc}", file=sys.stderr)
            time.sleep(5)


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(4 * 1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def cmd_upload(repo: str, tag: str, token: str, target_dir: pathlib.Path, prefix: str) -> int:
    rel = get_or_create_release(repo, tag, token, create=True)
    assert rel is not None
    stage = ROOT / "build" / "_state_tmp"
    if stage.exists():
        shutil.rmtree(stage)
    stage.mkdir(parents=True, exist_ok=True)

    chunk_prefix = stage / f"{prefix}.tar.zst."
    parent = target_dir.parent
    name = target_dir.name
    p1 = subprocess.Popen(["tar", "-C", str(parent), "-cf", "-", name], stdout=subprocess.PIPE)
    p2 = subprocess.Popen(["zstd", "-T0", "-3", "-c"], stdin=p1.stdout, stdout=subprocess.PIPE)
    p3 = subprocess.run(["split", "-b", str(CHUNK_BYTES), "-d", "-a", "3", "-", str(chunk_prefix)], stdin=p2.stdout, check=True)
    p1.wait()
    p2.wait()
    if p1.returncode != 0 or p2.returncode != 0 or p3.returncode != 0:
        raise RuntimeError("Failed compressing/splitting state archive")

    chunks = sorted(stage.glob(f"{prefix}.tar.zst.*"))
    manifest = {
        "prefix": prefix,
        "chunks": [{"name": c.name, "size": c.stat().st_size, "sha256": sha256_file(c)} for c in chunks],
    }
    manifest_path = stage / f"{prefix}-manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    # Delete existing assets matching this prefix before uploading replacements
    for asset in rel.get("assets", []):
        if asset["name"].startswith(f"{prefix}.tar.zst.") or asset["name"] == f"{prefix}-manifest.json":
            gh_json("DELETE", f"https://api.github.com/repos/{repo}/releases/assets/{asset['id']}", token)

    for c in chunks:
        print(f"Uploading {c.name} ({c.stat().st_size / (1024 * 1024):.1f} MiB)")
        upload_asset(rel["upload_url"], c, token)
    upload_asset(rel["upload_url"], manifest_path, token)
    shutil.rmtree(stage)
    print(f"Uploaded {len(chunks)} state chunk(s) to {tag}")
    return 0


def cmd_download(repo: str, tag: str, token: str, dest_parent: pathlib.Path, prefix: str) -> int:
    rel = get_or_create_release(repo, tag, token, create=False)
    if not rel:
        raise RuntimeError(f"Release {tag} not found")
    assets = {a["name"]: a for a in rel.get("assets", [])}
    m_name = f"{prefix}-manifest.json"
    if m_name not in assets:
        raise RuntimeError(f"Missing {m_name} in release {tag}")

    stage = ROOT / "build" / "_state_tmp"
    if stage.exists():
        shutil.rmtree(stage)
    stage.mkdir(parents=True, exist_ok=True)

    def dl_asset(asset: dict, out_path: pathlib.Path) -> None:
        req = urllib.request.Request(
            asset["url"],
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/octet-stream",
                "User-Agent": "spaceship-ci-state/1.0",
            },
        )
        with urllib.request.urlopen(req, timeout=900) as resp, open(out_path, "wb") as out_f:
            shutil.copyfileobj(resp, out_f, length=4 * 1024 * 1024)

    m_path = stage / m_name
    dl_asset(assets[m_name], m_path)
    manifest = json.loads(m_path.read_text(encoding="utf-8"))

    chunk_paths = []
    for entry in manifest["chunks"]:
        cname = entry["name"]
        cpath = stage / cname
        print(f"Downloading {cname}")
        dl_asset(assets[cname], cpath)
        actual = sha256_file(cpath)
        if actual != entry["sha256"]:
            raise RuntimeError(f"Chunk {cname} SHA-256 mismatch: {actual} != {entry['sha256']}")
        chunk_paths.append(cpath)

    dest_parent.mkdir(parents=True, exist_ok=True)
    cat_cmd = ["cat", *[str(p) for p in chunk_paths]]
    p1 = subprocess.Popen(cat_cmd, stdout=subprocess.PIPE)
    p2 = subprocess.Popen(["zstd", "-d", "-c"], stdin=p1.stdout, stdout=subprocess.PIPE)
    p3 = subprocess.run(["tar", "-C", str(dest_parent), "-xf", "-"], stdin=p2.stdout, check=True)
    p1.wait()
    p2.wait()
    if p1.returncode != 0 or p2.returncode != 0 or p3.returncode != 0:
        raise RuntimeError("Failed reassembling/extracting state archive")
    shutil.rmtree(stage)
    print(f"Restored {len(chunk_paths)} chunk(s) into {dest_parent}")
    return 0


def cmd_cleanup(repo: str, tag: str, token: str) -> int:
    rel = get_or_create_release(repo, tag, token, create=False)
    if rel:
        st, _ = gh_json("DELETE", f"https://api.github.com/repos/{repo}/releases/{rel['id']}", token)
        print(f"Deleted draft release {tag}: HTTP {st}")
    gh_json("DELETE", f"https://api.github.com/repos/{repo}/git/refs/tags/{tag}", token)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("upload", "download", "cleanup"):
        p = sub.add_parser(name)
        p.add_argument("--repo", required=True)
        p.add_argument("--tag", required=True)
        if name != "cleanup":
            p.add_argument("--path", type=pathlib.Path, required=True)
            p.add_argument("--prefix", default="out-state")

    args = ap.parse_args()
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or ""
    if not token:
        print("Missing GITHUB_TOKEN environment variable", file=sys.stderr)
        return 2

    if args.cmd == "upload":
        return cmd_upload(args.repo, args.tag, token, args.path, args.prefix)
    if args.cmd == "download":
        return cmd_download(args.repo, args.tag, token, args.path, args.prefix)
    return cmd_cleanup(args.repo, args.tag, token)


if __name__ == "__main__":
    sys.exit(main())
