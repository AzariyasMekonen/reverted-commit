# The Commit You Reverted · Hard

*Ticket #009 — channel: supply-chain — "Gone," they said.*

- **Category:** Supply Chain / Git DFIR
- **Difficulty:** Hard
- **Points:** 150
- **Handout:** `handout/nightfall-utils-workstation.tar.gz`
  (a full workstation snapshot of the `nightfall-utils` ops repo — includes `.git`)

## Player-facing prompt

> **Ticket #009 — "Someone pushed a cloud key, then 'reverted' it"**
>
> Amir worked on the October cohort bootstrap right after midnight on `2025-11-03`,
> panicked, and wiped his tracks. Earlier that day he also pushed and reverted an
> older env file (`2025-11-02`), and policy claims all staging tokens were rotated—
> yet the staging API still accepts the October cohort deploy key if you can
> reconstruct it and pass its HMAC challenge-response.
>
> Attached: a snapshot of Amir's working copy (`nightfall-utils-workstation.tar.gz`).
>
> Reconstruct the deploy key, verify its `key_id` locally using `lib/nightfall.py`,
> fetch a challenge from `GET http://<chall-host>:5005/v1/stage2/challenge`, and
> submit your HMAC-SHA256 signature to `POST http://<chall-host>:5005/v1/stage2/deploy-token`
> (note: failed attempts are strictly rate-limited; see `/health` for a smoke check).
>
> The endpoint answers with a stage-two instruction; the flag is in the response.

## Flag

Dynamic per-player/team flag injected at runtime by the Adwa CTF platform via
`FLAG` / `ADWA_FLAG` / `CHALLENGE_FLAG` environment variables or `/flag` (`/app/flag.txt`).
(Local dev placeholder when unset: `AdwaCTF{reverted-commit_local_dev_placeholder}`.)

## The true story of the repo (designer view)

| Artifact | Location in Git | Purpose |
|---|---|---|
| `c1` `runner toolkit: first import` | `main` | initial repo (`README.md`, `lib/nightfall.py`, `config/settings.yml`) |
| `c2`→`c3` `Add staging bootstrap env` / `Revert` | `main` | **honeytrap** rotated token (`nf_stg_rotated_2025_11_02_83aa19`) |
| `d1`–`d4` `WIP`/`temp`/`hotfix`/`scratch` resets | `HEAD` reflog + `ORIG_HEAD` | **decoys** in `git log -g` (`ORIG_HEAD` points to `d4`, not the real commit) |
| Decoy worktrees & stashes | dangling commits | `september-2025`, `canary-2025`, `november-prep` noise |
| **Real Part 1:** `config/cohort_seed.json` | dangling commit (removed `git worktree`) | committed at `2025-11-03 00:02:14 +0000`, absent from `HEAD` reflog |
| **Real Part 2:** `.cache/oct_recovery.b85` | 3rd parent (`^3`) of dropped `git stash -u` | `git show <sha>` only shows `settings.yml`; untracked Base85 token is in `<sha>^3` |
| **Real Part 3:** `NF2B` 42-byte binary blob | dangling blob (`git add` + `git reset`, never committed) | XOR-masked with `sha256(b"nf2b:" + cohort_seed)` + CRC32; zero plaintext strings |
| `c5`–`c6` morning commits | `main` | `lib/nightfall.py` documents KDF, `NF2B` decoding, `EXPECTED_KEY_ID`, and HMAC protocol |

- **No plaintext live key exists anywhere in the snapshot.** You must locate all
  three distinct Git-internal artifacts, decode the binary `NF2B` blob using the
  worktree `cohort_seed`, extract the Base85 token from the stash's `^3` parent,
  and run PBKDF2-HMAC-SHA256 (100,000 iterations) to derive the 32-byte key.
- `lib/nightfall.py` provides `EXPECTED_KEY_ID = "4fc6dbcb"` so solvers can verify
  reconstruction **offline** before touching the rate-limited staging API.

## Intended solve path (what a player does)

1. Unpack the snapshot and read `lib/nightfall.py` to understand the 3-component
   key derivation (`cohort_seed`, `NF2B` binary shard, `stash_token`), `EXPECTED_KEY_ID`,
   and the two-step HMAC challenge-response protocol.
2. Check `git log` and `git log -g` — recognize `c2`/`c3` (rotated honeytrap) and
   `d1`–`d4` / `ORIG_HEAD` (decoy resets).
3. Run `git fsck --no-reflogs` to surface all dangling commits and blobs (including
   objects created in removed worktrees and dropped stashes that never entered `HEAD`'s reflog).
4. Inspect the `2025-11-03 00:02:14` worktree commit for `config/cohort_seed.json` (`october-2025`).
5. Notice the 3-parent `git stash -u` dangling commit (`pre-deploy october-2025`) and
   inspect its 3rd parent (`<sha>^3`) to extract `.cache/oct_recovery.b85`.
6. Scan dangling blobs for the `NF2B\x01\x00` magic header, decode & CRC32-verify with
   `cohort_seed`, and confirm `key_id(deploy_key) == "4fc6dbcb"`.
7. Fetch a 15s single-use nonce from `GET /v1/stage2/challenge`, sign
   `f"{challenge_id}:{nonce}:october-2025"`, and `POST /v1/stage2/deploy-token` → flag.

## Progressive hints

<details><summary>Hint 1 (free, safety net)</summary>
Commits created inside a temporary <code>git worktree</code> or dropped <code>git stash</code> don't appear in <code>main</code>'s reflog once the worktree and branch are deleted. Check <code>git fsck --no-reflogs</code> and read <code>lib/nightfall.py</code>.
</details>

<details><summary>Hint 2 (100 pts)</summary>
A <code>git stash -u</code> commit has <strong>three parents</strong>: <code>git show &lt;sha&gt;</code> hides untracked files, which live in <code>&lt;sha&gt;^3</code>. Meanwhile, staged-then-reset files that were never committed exist only as <code>dangling blob</code> objects.
</details>

<details><summary>Hint 3 (50 pts, last resort)</summary>
Combine <code>config/cohort_seed.json</code> (worktree commit), <code>.cache/oct_recovery.b85</code> (<code>&lt;stash&gt;^3</code>), and the 42-byte <code>NF2B\x01\x00</code> dangling blob using the helpers in <code>lib/nightfall.py</code> until <code>key_id == "4fc6dbcb"</code>.
</details>

## Build / run / solve

```sh
./build.sh       # (re)generates the workstation snapshot deterministically
./run.sh         # staging API on :5005
python3 solve.py # end-to-end automated proof (prints the flag)
```

## Docker layout

- `staging-api/` — stateless non-root Flask service exposing `:5005` (`GET /health`,
  `GET /v1/stage2/challenge`, `POST /v1/stage2/deploy-token`). Reads the runtime
  dynamic flag from `FLAG` / `ADWA_FLAG` / `CHALLENGE_FLAG` or `/flag` (`/app/flag.txt`),
  works under hardened defaults (`CapDrop: ALL`, `no-new-privileges`, read-only rootfs),
  and enforces single-use 15s nonces, HMAC-SHA256 verification, honeytrap rejection on
  `ROTATED_KEY`, challenge-minting limits (10/min), decoy credential spraying detection
  (300s lock), honeypot scanner routes (`/flag`, `/admin`, `/.env`, `/.git/config`,
  `/debug`), and per-IP rate limiting (5 failures / 60s → `429`).

## Unintended-solve sweep (closed)

- `strings` / `grep -r nf_stg_` across `.git/objects/` yields only decoy/rotated tokens;
  the real `NF2B` shard is raw binary XOR-masked with `sha256(b"nf2b:" + cohort_seed)`.
- A valid-CRC decoy `NF2B` blob (`canary-2025`) decrypts cleanly with the `canary-2025`
  worktree seed (`key_id: 9b12a04e`), catching scripts that skip `EXPECTED_KEY_ID` verification.
- `.git/ORIG_HEAD` points to `d4` (`chore: temporary scratch settings`), a decoy.
- `HEAD` reflog (`git log -g`) contains only `c1`–`c3`, `d1`–`d4`, and `c5`–`c6`;
  none of the three real artifacts appear in `HEAD` reflog.
- Brute-forcing `POST /v1/stage2/deploy-token` or probing common paths is blocked by
  15s single-use nonces, decoy-spraying locks, and per-IP rate limits.
