#!/bin/sh
# build.sh — deterministically constructs the hardened handout workstation tarball.
set -eu
cd "$(dirname "$0")"

WORK=$(mktemp -d)
WT_BASE=$(mktemp -d)
OUT=handout/nightfall-utils-workstation.tar.gz
mkdir -p handout

export GIT_AUTHOR_NAME="amir.h"
export GIT_AUTHOR_EMAIL="amir.h@nightfall-hosting.example"
export GIT_COMMITTER_NAME="$GIT_AUTHOR_NAME"
export GIT_COMMITTER_EMAIL="$GIT_AUTHOR_EMAIL"

commit_at() {
    REPO="$1"
    DATE="$2"
    MSG="$3"
    GIT_AUTHOR_DATE="$DATE" GIT_COMMITTER_DATE="$DATE" \
        git -C "$REPO" commit -q -m "$MSG"
}

git -C "$WORK" init -q -b main
mkdir -p "$WORK/lib" "$WORK/config"

# --- c1: initial project ------------------------------------------------------
cat > "$WORK/README.md" <<'EOF'
# nightfall-utils

Internal ops helper for Nightfall Hosting runners.
See `lib/nightfall.py` for the stage-2 deploy-token client specification.
EOF

cat > "$WORK/lib/nightfall.py" <<'EOF'
"""Runner helpers (borrowed from the fleet toolkit)."""


def healthcheck(node: str) -> str:
    return f"runner {node}: ok"
EOF

printf 'n=0\ncohort=default\n' > "$WORK/config/settings.yml"
git -C "$WORK" add -A
commit_at "$WORK" "2025-10-28 09:15:00 +0000" "runner toolkit: first import"

# --- c2: accidental push (honeytrap) ------------------------------------------
cat > "$WORK/config/staging_bootstrap.env" <<'EOF'
# staging bootstrap (rotated 2025-11-02 after incident 8841)
NIGHTFALL_STAGING_TOKEN=nf_stg_rotated_2025_11_02_83aa19
EOF
git -C "$WORK" add -A
commit_at "$WORK" "2025-11-02 14:22:10 +0000" "Add staging bootstrap env (oops — should not have pushed)"

# --- c3: the visible revert ---------------------------------------------------
GIT_AUTHOR_DATE="2025-11-02 14:23:05 +0000" \
GIT_COMMITTER_DATE="2025-11-02 14:23:05 +0000" \
    git -C "$WORK" revert --no-edit HEAD >/dev/null
mkdir -p "$WORK/config"

# --- d1..d3: decoy reset commits (visible in HEAD reflog) ---------------------
cat > "$WORK/config/dev_token.env" <<'EOF'
# local dev test token (revoked)
NIGHTFALL_STAGING_TOKEN=nf_stg_dev_4410ab99e1c20012
EOF
git -C "$WORK" add -A
commit_at "$WORK" "2025-11-02 18:10:00 +0000" "WIP: staging key test"
git -C "$WORK" reset -q --hard HEAD~1

cat > "$WORK/config/canary.key" <<'EOF'
# canary bootstrap (decommissioned)
NIGHTFALL_CLOUD_KEY=nf_stg_canary_7721fe0291aa4021
EOF
git -C "$WORK" add -A
commit_at "$WORK" "2025-11-02 19:45:00 +0000" "temp: canary bootstrap"
git -C "$WORK" reset -q --hard HEAD~1

cat > "$WORK/config/cloud_bootstrap.key" <<'EOF'
# revoked hotfix token — do not deploy
NIGHTFALL_CLOUD_KEY=nf_stg_revoked_0091ac3388de1104
EOF
git -C "$WORK" add -A
commit_at "$WORK" "2025-11-02 22:30:00 +0000" "hotfix: staging deploy token"
git -C "$WORK" reset -q --hard HEAD~1

# --- decoy worktree commits & stashes (absent from HEAD reflog) ---------------
create_decoy_wt() {
    BNAME="$1"
    DATE="$2"
    COHORT="$3"
    SEED="$4"
    B85="$5"
    MSG="$6"
    WT="$WT_BASE/$BNAME"

    git -C "$WORK" worktree add -q -b "$BNAME" "$WT"
    cat > "$WT/config/cohort_seed.json" <<EOF
{
  "cohort": "$COHORT",
  "seed_hex": "$SEED",
  "status": "archived"
}
EOF
    git -C "$WT" add -A
    commit_at "$WT" "$DATE" "$MSG"

    # Also stash an untracked decoy recovery file in a separate detached step
    git -C "$WT" checkout -q --detach HEAD~1
    printf 'n=9\ncohort=%s\n' "$COHORT" > "$WT/config/settings.yml"
    mkdir -p "$WT/.cache"
    printf '# %s decoy stash\n%s\n' "$COHORT" "$B85" > "$WT/.cache/recovery.b85"
    GIT_AUTHOR_DATE="$DATE" GIT_COMMITTER_DATE="$DATE" \
        git -C "$WT" stash push -q -u -m "wip $COHORT"
    git -C "$WT" stash drop -q

    git -C "$WORK" worktree remove --force "$WT"
    git -C "$WORK" branch -D "$BNAME" >/dev/null
}

create_decoy_wt "cohort/september-2025" "2025-11-01 11:04:00 +0000" \
    "september-2025" "11223344556677889900aabbccddeeff" \
    "00000000000000000000" "Wire September cohort bootstrap"

create_decoy_wt "cohort/canary-2025" "2025-11-02 20:15:00 +0000" \
    "canary-2025" "deadbeefcafebabe0123456789abcdef" \
    "Q1rX9aP2vL8nM4kZ7wB3" "Wire Canary cohort bootstrap"

create_decoy_wt "cohort/november-prep" "2025-11-03 01:12:00 +0000" \
    "november-prep" "99887766554433221100ffeeddccbbaa" \
    "Z9yX8wV7uT6sR5qP4oN3" "Prep November cohort bootstrap"

# --- REAL ARTIFACT 1: removed worktree commit (2025-11-03 00:02:14) -----------
WT_REAL="$WT_BASE/oct-seed"
git -C "$WORK" worktree add -q -b "cohort/october-seed" "$WT_REAL"
cat > "$WT_REAL/config/cohort_seed.json" <<'EOF'
{
  "cohort": "october-2025",
  "seed_hex": "3f9a1c84d207b5e64189a0c37e2d541b",
  "note": "october-2025 bootstrap seed; pair with pre-deploy stash snapshot and staged nf2b shard"
}
EOF
git -C "$WT_REAL" add -A
commit_at "$WT_REAL" "2025-11-03 00:02:14 +0000" "Wire October cohort bootstrap"
git -C "$WORK" worktree remove --force "$WT_REAL"
git -C "$WORK" branch -D "cohort/october-seed" >/dev/null

# --- REAL ARTIFACT 2: dropped git stash -u (untracked file in ^3) -------------
WT_STASH="$WT_BASE/oct-stash"
git -C "$WORK" worktree add -q -b "cohort/october-stash" "$WT_STASH"
printf 'n=2\ncohort=october-2025\n' > "$WT_STASH/config/settings.yml"
mkdir -p "$WT_STASH/.cache"
cat > "$WT_STASH/.cache/oct_recovery.b85" <<'EOF'
# october-2025 pre-deploy recovery token (Base85, 16 bytes)
q!{zilE!{p5J=gg!{=WC
EOF
GIT_AUTHOR_DATE="2025-11-03 00:03:40 +0000" \
GIT_COMMITTER_DATE="2025-11-03 00:03:40 +0000" \
    git -C "$WT_STASH" stash push -q -u -m "pre-deploy october-2025"
git -C "$WT_STASH" stash drop -q
git -C "$WORK" worktree remove --force "$WT_STASH"
git -C "$WORK" branch -D "cohort/october-stash" >/dev/null

# --- REAL ARTIFACT 3 + decoy dangling blobs (staged & reset, never committed) -
python3 - "$WORK" <<'PY'
import hashlib, os, struct, subprocess, sys, zlib

work = sys.argv[1]

def stage_and_drop(relpath: str, data: bytes) -> None:
    full = os.path.join(work, relpath)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, "wb") as f:
        f.write(data)
    subprocess.run(["git", "-C", work, "add", "-f", relpath], check=True)
    subprocess.run(["git", "-C", work, "reset", "-q", "HEAD", "--", relpath], check=True)
    os.remove(full)

# Text/log decoy blobs
decoys_text = [
    b"NIGHTFALL_STAGING_TOKEN=nf_stg_fake_1111222233334444\n",
    b"NIGHTFALL_CLOUD_KEY=nf_stg_expired_aaaa1111bbbb2222\n",
    b"2025-11-02T23:58:01Z INFO runner-04 healthcheck ok\n",
    b"2025-11-02T23:59:42Z WARN incident-8841 rotated old staging key\n",
    b'{"cohort":"legacy","seed_hex":"00000000000000000000000000000000"}\n',
    b"export STAGE2_URL=http://staging-internal:5005\n",
    b"runner-pool=eu-west-2\nmax_retries=3\n",
    b"TODO: clean up .cache/ before archiving workstation\n",
    b"Authorization: Bearer nf_stg_rotated_2025_11_02_83aa19\n",
    b"sha256: e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855\n",
    b"debug_mode=false\nlog_level=warn\n",
    b"cohort=september-2025\nrevoked=true\n",
]
for idx, payload in enumerate(decoys_text):
    stage_and_drop(f"tmp/scratch_{idx}.txt", payload)

# Decoy NF2B binary blobs (wrong CRC, decoy seed, or valid-CRC canary-2025 trap)
canary_blob = bytes.fromhex(
    "4e463242010057d1cd1d23a5c3c203db26e1864a144988393c6d5638beab0d88103aef83bb492d6319b5"
)
stage_and_drop("config/.canary.nf2b", canary_blob)

for idx in range(3):
    decoy_seed = hashlib.sha256(f"decoy-seed-{idx}".encode()).digest()[:16]
    decoy_shard = hashlib.sha256(f"decoy-shard-{idx}".encode()).digest()
    mask = hashlib.sha256(b"nf2b:" + decoy_seed).digest()
    enc = bytes(a ^ b for a, b in zip(decoy_shard, mask))
    crc = zlib.crc32(enc) & 0xFFFFFFFF
    if idx == 0:
        crc ^= 0x12345678  # corrupted CRC decoy
    stage_and_drop(f"config/.decoy_{idx}.nf2b", b"NF2B\x01\x00" + struct.pack(">I", crc) + enc)

# Random binary noise blobs
for idx in range(3):
    noise = zlib.compress(hashlib.sha512(f"noise-{idx}".encode()).digest() * 2)
    stage_and_drop(f"tmp/.cache_{idx}.bin", noise)

# Real NF2B binary blob (42 bytes, no plaintext strings)
real_blob = bytes.fromhex(
    "4e463242010080118dd703d559d10347254297f765b6c3f547dbae302462e087dbb4bfad976f2a7b8830"
)
stage_and_drop("config/.shard.nf2b", real_blob)
PY

# --- c5+: morning commits on main ---------------------------------------------
cat > "$WORK/lib/nightfall.py" <<'EOF'
"""Nightfall runner helpers and Stage-2 deploy-token client."""
import base64
import hashlib
import hmac
import struct
import zlib

COHORT = "october-2025"
EXPECTED_KEY_ID = "4fc6dbcb"
NF2B_MAGIC = b"NF2B\x01\x00"


def healthcheck(node: str) -> str:
    return f"runner {node}: ok"


def heal(node: str) -> str:
    return f"runner {node}: healed"


def decode_shard_blob(raw: bytes, cohort_seed: bytes) -> bytes:
    """Decode and CRC-verify an NF2B binary shard using the cohort seed."""
    if len(raw) != 42 or raw[:6] != NF2B_MAGIC:
        raise ValueError("invalid NF2B shard header or length")
    (expected_crc,) = struct.unpack(">I", raw[6:10])
    enc = raw[10:]
    if (zlib.crc32(enc) & 0xFFFFFFFF) != expected_crc:
        raise ValueError("NF2B shard CRC32 mismatch")
    mask = hashlib.sha256(b"nf2b:" + cohort_seed).digest()
    return bytes(a ^ b for a, b in zip(enc, mask))


def parse_stash_token(b85_text: str) -> bytes:
    """Decode the 16-byte Base85 recovery token from the pre-deploy stash."""
    for line in b85_text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        raw = base64.b85decode(line.encode("ascii"))
        if len(raw) == 16:
            return raw
    raise ValueError("no 16-byte Base85 token found")


def derive_deploy_key(
    cohort_seed: bytes, staged_shard: bytes, stash_token: bytes
) -> bytes:
    """Derive the 32-byte October cohort deploy key."""
    return hashlib.pbkdf2_hmac(
        "sha256",
        staged_shard + stash_token,
        f"nightfall-{COHORT}:".encode() + cohort_seed,
        100_000,
        dklen=32,
    )


def key_id(deploy_key: bytes) -> str:
    return hashlib.sha256(deploy_key).hexdigest()[:8]


def sign_challenge(deploy_key: bytes, challenge_id: str, nonce: str) -> str:
    msg = f"{challenge_id}:{nonce}:{COHORT}".encode()
    return hmac.new(deploy_key, msg, hashlib.sha256).hexdigest()
EOF

git -C "$WORK" add -A
commit_at "$WORK" "2025-11-03 08:30:00 +0000" "runner toolkit: heal() and stage2 HMAC client"

cat > "$WORK/config/settings.yml" <<'EOF'
n=1
cohort=october-2025
stage2_auth=hmac-sha256
EOF
git -C "$WORK" add -A
commit_at "$WORK" "2025-11-03 09:05:00 +0000" "settings: seed"

# --- d4: final decoy reset so ORIG_HEAD points to a decoy ---------------------
cat > "$WORK/config/scratch.yml" <<'EOF'
debug=true
EOF
git -C "$WORK" add -A
commit_at "$WORK" "2025-11-03 09:10:00 +0000" "chore: temporary scratch settings"
git -C "$WORK" reset -q --hard HEAD~1

# Remove empty temp dirs if left behind
rmdir "$WORK/tmp" 2>/dev/null || true

tar -czf "$OUT" -C "$WORK" .
rm -rf "$WORK" "$WT_BASE"
echo "built $OUT"
