---
name: jenkins-bisect
description: >-
  Bisect failures from the Jenkins CI instance (jenkins_url in config.json):
  build failures (GCC, libgcc, glibc, linux kernel, newlib, binutils) and
  DejaGnu testsuite regressions. Resolves the job's exact Docker image from
  Jenkins cloud config, diffs good/bad MANIFEST SHAs, reproduces inside a
  container, extracts a fast standalone reproducer when possible, and bisects
  to the offending commit. Use when the user asks to bisect or investigate a
  Jenkins job failure.
---

# Jenkins Bisect

The user is a GCC expert: keep output terse. Never touch active Jenkins agent
containers (`agent_container_glob`), never mount the `sources` mount read-write,
and never run `ccache -z`.

## Configuration

Everything specific to the user is in `config.json` next to this file (scripts
take `--config FILE` to override it). Read it before the first run of a session.
Below, `<key>` means that key's value.

| Key | Meaning |
|---|---|
| `jenkins_url`, `jenkins_user` | Jenkins instance and login |
| `jenkins_token_file` | Jenkins API token, mode 600 |
| `default_cloud` | Cloud to search for the job's label if `/manage/cloud/` lists none (default `Docker Swarm`) |
| `agent_container_glob` | Names of Jenkins agent containers, never touched |
| `mounts` | Host directories mounted into the bisect container: `role` (`ccache` rw, `sources` ro), `host`, `container`, `ro` |
| `src_dir` | Source clones inside the container |
| `build_dir` | Build directories inside the container |
| `work_dir` | Work dir inside the container; shared scripts go in `<work_dir>/scripts` |
| `build_suffix` | `GCC_BUILD_SUFFIX` for the shared build scripts |
| `container_prefix` | Bisect containers are named `<container_prefix><job>` |
| `upstream_repos` | Upstream URL per `MANIFEST` repo, for commits newer than the `sources` snapshot |
| `user`, `imap_host`, `imap_port`, `password_file`, `mail_folder`, `mail_to` | IMAP settings for mailed reports |
| `delivery` | `interactive` or `mail` |

If `config.json` is missing or lacks a key, the scripts stop and name what is
missing: tell the user, and don't guess values. `launch-container.sh` passes
`src_dir` and `build_dir` to the shared `gcc-common/container` scripts as
`GCC_SRC_DIR` and `GCC_BUILD_ROOT`, set when the container is created: after
changing either key, recreate the container.

## Scripts & Shared Infrastructure

- Skill scripts (`scripts/`):
  - `jenkins-fetch.py`: query Jenkins job config, resolve cloud Docker image,
    find `good..bad` builds, diff `MANIFEST`, and fetch `consoleText` + `log`.
  - `launch-container.sh`: start/reuse `<container_prefix><job>` from the job's
    exact Docker image with the configured `mounts`, plus `gcc-common/container/*`
    scripts in `<work_dir>/scripts`. (Do not mount or use `gcc-archive` in this
    skill.)
- Shared tools (`../gcc-common/`):
  - `container/{auto-bisect.sh,bisect-step.sh,build-cross.sh,build-bu.sh,build-libgcc.sh,build-newlib.sh,run-qemu.sh,run-x86.sh}`
  - `imap-append.py` (when mail delivery is requested)

## 1. Fetch Jenkins Failure Metadata

Run `scripts/jenkins-fetch.py` for the requested job (and optional `--bad` /
`--good` build numbers):

```bash
python3 -I ~/.claude/skills/jenkins-bisect/scripts/jenkins-fetch.py \
  --job <job> --save-dir /tmp/jbisect-<job>
```

Check:
- **Label -> Docker image**: resolved automatically from `<assignedNode>` in
  `/job/<job>/config.xml` via `/manage/cloud/<cloud>/configure`.
- **Builds**: defaults to `bad` = first failing build in the current failing
  streak (narrowest range), `good` = last `SUCCESS` build before `bad`.
- **MANIFEST diff**: exact `good -> bad` commit SHAs for `gcc`, `binutils-gdb`,
  `glibc`, `linux`, `newlib-cygwin`, `patches`, etc.
- **Failure logs**: check both sources depending on failure type:
  - `consoleText`: build phases (`Building binutils/GCC/libgcc/kernel/glibc`)
    and DejaGnu testsuite diffs (`## Differences found`).
  - `artifact/log` (or `artifact/log.gz`): full build output, exact compile
    commands, and compiler errors/ICEs.
  - `artifact/testresults/*.sum.gz` (when present): archived DejaGnu `.sum`
    files for testsuite regressions.

## 2. Launch the Job's Docker Container

Start a dedicated container using the job's resolved Docker image:

```bash
~/.claude/skills/jenkins-bisect/scripts/launch-container.sh <container_prefix><job> <image>
```

Always run commands inside it with `docker exec <container_prefix><job> bash -lc '...'`
so `/usr/lib/ccache` is first in `PATH`.

Clone needed source repos locally inside `<src_dir>/` from
`<sources>/<repo>` (the `sources` mount's container path; fast local
copy/clone), configure `safe.directory`, and `git fetch` if the `MANIFEST` SHA
is newer than the volume snapshot:

```bash
docker exec <container_prefix><job> bash -lc '
  for r in gcc binutils-gdb glibc linux; do
    [ -d <sources>/$r ] || continue
    [ -d <src_dir>/$r/.git ] || git clone --shared <sources>/$r <src_dir>/$r
    git config --global --add safe.directory <src_dir>/$r
  done
'
```

Note: `git clone --shared --no-checkout` avoids copying gigabytes while keeping
`<sources>` strictly read-only (`launch-container.sh` sets
`safe.directory "*"`). If `git cat-file -e <bad_sha>` fails, point `origin` at
the repo's URL in `upstream_repos` (they match `patches/jobs/setupsources.sh`)
and `git fetch origin master`.

## 3. Reproduce & Extract a Fast Standalone Reproducer

Work dir inside the container: `<work_dir>/<job>-<bad>/`.
Create `check.sh` there (takes the `gcc/` build dir as `$1`; exit `0` = good,
`1` = bad, `2` = untestable).

Choose the fastest faithful reproducer for the failure class:

1. **GCC ICE or compile error while building glibc / linux / libgcc / newlib**:
   - The Jenkins job scripts (`patches/jobs/*.sh`) are written for full CI runs
     (wipe `*-obj`, pull `master`, run all phases) and are not suited for
     bisect steps; use them as the reference recipe and adapt/strip them down
     inside the container (e.g. `--enable-languages=c` for a C ICE; targeted
     glibc `make <subdir>/subdir_lib` without overriding `subdir=...`).
   - Re-run the exact failing compiler command with `-save-temps` (or `-E`) to
     capture a self-contained preprocessed `.i` / `.ii` file in the work dir.
   - Verify that invoking `"$1/cc1"` (or `"$1/cc1plus"`) with `-isystem "$1/include"`
     and the exact flags reproduces the ICE / compile error in <1s.
2. **DejaGnu testsuite regression (`## Differences found`)**:
   - **Never run the full testsuite** — only run the specific failing test(s).
   - Extract the failing testcase(s) and flags from `console.txt` / the `.c`/`.cc`
     `dg-options` directives.
   - Write `check.sh` to compile with `"$1/cc1"` / `"$1/cc1plus"` (with
     `-isystem "$1/include"` when target headers like `riscv_vector.h` are
     included, and `-dumpbase <name>` when checking `-fdump-*` files) for
     `scan-assembler`, `scan-*-dump`, `dg-error`, or ICE checks, or
     `"$1/xgcc" -B"$1"` + QEMU for execution regressions.
   - If multiple distinct tests fail, test all of them patched vs. unpatched
     first so local-patch regressions are separated from upstream regressions
     before bisecting.
3. **GCC self-build failure (`Building GCC`)**:
   - Bisect directly with `git bisect` on `make all-gcc` (or `check.sh`
     checking the failing build artifact).
4. **Local `patches/<tool>/*.patch` & component attribution check**:
   - `setupsources.sh` applies `patches/<tool>/*.patch` (at the `bad` `MANIFEST`
     `patches` SHA). It is possible — though uncommon — for one of those local
     patches to be the root cause.
   - Standard order: verify the failure **with** `patches/gcc/*.patch` applied,
     then remove the patches from `gcc` (`git checkout -- .`) and **re-verify**:
     - If it **still fails** unpatched (the common case): bisect upstream `gcc`
       cleanly from `good_gcc..bad_gcc`.
     - If it **passes** unpatched: bisect/isolate which `patches/gcc/*.patch`
       (or `patches` commit between `good..bad`) causes it.
   - Focus bisection on `gcc` by default (that is the primary purpose of this
     tester). Before bisecting `gcc`, verify the reproducer **fails** on
     `bad_gcc` and **passes** on `good_gcc`. Only bisect another repo in
     `MANIFEST` (`glibc`, `binutils-gdb`, `linux`, `newlib-cygwin`) if
     `good_gcc` also fails or `good_gcc == bad_gcc`.

## 4. Bisect

For GCC regressions, run `gcc-common/container/auto-bisect.sh` with
`BISECT_MODE=intro` and `ARCHIVE=/nonexistent` (do not archive or probe
`gcc-archive`: Jenkins trees may have local `patches/gcc/*.patch` applied and
must not pollute the shared compiler archive; ccache handles incremental
rebuilds quickly):

```bash
docker exec <container_prefix><job> bash -lc '
  BISECT_MODE=intro \
  ARCHIVE=/nonexistent \
  GCC_WORK_DIR=<work_dir> \
  GCC_SRC_TREE=<src_dir>/gcc \
  GCC_BUILD_SUFFIX=<build_suffix> \
  <work_dir>/scripts/auto-bisect.sh \
    <job>-<bad> <target> <bad_gcc_sha> <good_gcc_sha>
'
```

- Check `<work_dir>/<job>-<bad>/progress.log` for
  `RESULT: first bad rNN-NNNN-g<hash> ...`.
- If the job requires `--enable-checking=yes` (or specific configure flags),
  write them to `<work_dir>/<id>/checking` or `<work_dir>/<id>/configure`
  before running `auto-bisect.sh`.
- Always confirm `<culprit>` fails and `<culprit>^` passes (auto-bisect
  verifies this; double-check `progress.log`).

## 5. Reduce the Testcase (`cvise`)

For failed builds with an extracted standalone `.i`/`.ii` reproducer, follow
**extract → bisect → reduce** (always reduce after bisecting so the report
includes a minimal testcase):
- Jenkins builder images generally lack `cvise`, while the host has
  `/usr/bin/cvise`.
- Copy `cc1`/`cc1plus` and the `.i` file to `/tmp/cvise-<job>/` on the host,
  verify it runs natively, trim compiler flags to the minimum that still
  reproduces (e.g. `-O2` alone), and run `cvise -n $(nproc) ./check.sh test.c`
  natively on the host (avoiding `docker exec` per-test overhead).

## 6. Report & Cleanup

Deliver interactively by default (or via `gcc-common/imap-append.py` if
`delivery` is `mail` or the user asks to mail it):

- **Job / Builds**: `<job>` (`good_build` -> `bad_build`, Jenkins URL)
- **Container image**: `<image>` (label `<assignedNode>`)
- **MANIFEST diff**: changed repos with `good..bad` SHAs
- **Failure**: build phase, failing file, exact ICE / error / test diff
- **Offending commit**: `rNN-NNNN-g<hash>`, author, date, subject, `git show --stat`
- **Reproducer**: exact standalone command and path to `.i`/reduced testcase
- **Cleanup**: note whether `<container_prefix><job>` and `/tmp/{jbisect,cvise}-<job>`
  were kept for inspection or removed (`docker rm -f <container_prefix><job>`).
