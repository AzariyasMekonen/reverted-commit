#!/usr/bin/env python3
"""solve.py — proves Ticket #009 (Hard) is solvable end-to-end.

1. Unpack the handout workstation snapshot.
2. Import lib/nightfall.py from the unpacked repo for KDF & NF2B decoding.
3. Inspect dangling commits via `git fsck --no-reflogs`:
   - Recover `cohort_seed` from the removed worktree commit (`config/cohort_seed.json`).
   - Recover `stash_token` from the 3rd parent (`<sha>^3`) of the dropped `git stash -u`.
4. Inspect dangling blobs for the `NF2B` binary shard staged & unstaged without commit.
5. Reconstruct the deploy key, verify `EXPECTED_KEY_ID` locally, and complete the
   two-step HMAC challenge-response against the staging API.
"""
import importlib.util
import json
import os
import re
import subprocess
import sys
import tarfile
import tempfile
import urllib.request

API = "http://localhost:5005"
HANDOUT = "handout/nightfall-utils-workstation.tar.gz"


def git(work: str, *args: str) -> bytes:
    return subprocess.run(
        ["git", "-C", work, *args],
        capture_output=True,
        check=True,
    ).stdout


def load_nightfall(work: str):
    path = os.path.join(work, "lib", "nightfall.py")
    spec = importlib.util.spec_from_file_location("nightfall", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main():
    with tempfile.TemporaryDirectory() as work:
        with tarfile.open(HANDOUT) as tf:
            tf.extractall(work)

        nf = load_nightfall(work)

        fsck_out = git(work, "fsck", "--no-reflogs").decode()
        dangling_commits = []
        dangling_blobs = []
        for line in fsck_out.splitlines():
            parts = line.split()
            if len(parts) == 3 and parts[0] == "dangling":
                if parts[1] == "commit":
                    dangling_commits.append(parts[2])
                elif parts[1] == "blob":
                    dangling_blobs.append(parts[2])

        cohort_seed = None
        stash_token = None

        for sha in dangling_commits:
            # 1) Check for worktree commit with config/cohort_seed.json
            tree_files = git(work, "ls-tree", "-r", "--name-only", sha).decode().splitlines()
            if "config/cohort_seed.json" in tree_files:
                doc = json.loads(git(work, "show", f"{sha}:config/cohort_seed.json"))
                if doc.get("cohort") == nf.COHORT:
                    cohort_seed = bytes.fromhex(doc["seed_hex"])

            # 2) Check for 3-parent `git stash -u` commit (untracked files in ^3)
            commit_hdr = git(work, "cat-file", "-p", sha).decode(errors="replace")
            parents = [
                ln.split()[1]
                for ln in commit_hdr.splitlines()
                if ln.startswith("parent ")
            ]
            if len(parents) == 3:
                p3 = parents[2]
                p3_files = git(work, "ls-tree", "-r", "--name-only", p3).decode().splitlines()
                if ".cache/oct_recovery.b85" in p3_files:
                    b85_text = git(work, "show", f"{p3}:.cache/oct_recovery.b85").decode()
                    stash_token = nf.parse_stash_token(b85_text)

        if not cohort_seed or not stash_token:
            sys.exit("failed to recover cohort_seed or stash_token from dangling commits")

        # 3) Find and CRC-verify the NF2B dangling blob
        staged_shard = None
        for bsha in dangling_blobs:
            raw = git(work, "cat-file", "blob", bsha)
            if not raw.startswith(nf.NF2B_MAGIC):
                continue
            try:
                candidate = nf.decode_shard_blob(raw, cohort_seed)
            except ValueError:
                continue
            key_candidate = nf.derive_deploy_key(cohort_seed, candidate, stash_token)
            if nf.key_id(key_candidate) == nf.EXPECTED_KEY_ID:
                staged_shard = candidate
                deploy_key = key_candidate
                break

        if not staged_shard:
            sys.exit("failed to recover valid NF2B shard matching EXPECTED_KEY_ID")

        kid = nf.key_id(deploy_key)
        print(f"[*] reconstructed deploy key_id: {kid}")

        # 4) Complete two-step HMAC challenge-response
        with urllib.request.urlopen(f"{API}/v1/stage2/challenge", timeout=15) as r:
            chal = json.load(r)

        sig = nf.sign_challenge(deploy_key, chal["challenge_id"], chal["nonce"])
        payload = json.dumps(
            {
                "challenge_id": chal["challenge_id"],
                "key_id": kid,
                "signature": sig,
            }
        ).encode()
        req = urllib.request.Request(
            f"{API}/v1/stage2/deploy-token",
            method="POST",
            data=payload,
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=15) as r:
            body = json.load(r)

        flag = body.get("flag")
        print(f"[*] staging says: {body.get('note')}")
        print(f"[+] FLAG: {flag}")
        assert flag and re.fullmatch(r"[A-Za-z0-9_-]+\{[^}]+\}", flag), (
            f"unexpected flag format: {flag!r}"
        )


if __name__ == "__main__":
    main()
