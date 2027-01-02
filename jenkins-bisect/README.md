# jenkins-bisect

Bisects failures from a Jenkins CI instance to the commit that caused them. It handles:
- build failures in GCC, libgcc, glibc, the Linux kernel, newlib and binutils
- DejaGnu testsuite regressions

It works in a container started from the same Docker image the Jenkins job uses, and never touches the Jenkins agents' own containers.

## Usage

| Goal | Example |
|------|---------|
| Bisect a job's current failure | `/jenkins-bisect <job>` |
| Bisect between specific builds | `/jenkins-bisect <job> bad 646 good 640` |
| Mail the report | `/jenkins-bisect <job> and mail the report` |

By default, `bad` is the first failing build of the current streak, which gives the narrowest range, and `good` is the last successful build before it.

The fetch script also works on its own:

```bash
S=~/.claude/skills/jenkins-bisect/scripts
python3 -I $S/jenkins-fetch.py --failing        # failing jobs (--list for all)
python3 -I $S/jenkins-fetch.py --job <job>      # image, builds, MANIFEST diff, errors
```

`--bad N` and `--good N` choose the builds, `--json` prints JSON, and `--save-dir DIR` saves the manifests, logs and `summary.json`.

## How it works

1. **Fetch:** `scripts/jenkins-fetch.py` reads the job's label and finds the matching Docker image in the Jenkins cloud configuration. It then picks the good and bad builds, compares their `MANIFEST` files, and fetches the logs.
2. **Container:** `scripts/launch-container.sh` starts or reuses `<container_prefix><job>` from that image and copies in the shared build scripts. Sources are cloned from a read-only mount.
3. **Reproduce:** finds the fastest check that still shows the failure (see below) and writes it as `check.sh`. The check must fail on the bad GCC and pass on the good one.
4. **Bisect:** `auto-bisect.sh` runs in `intro` mode and confirms that the culprit fails and its parent passes.
5. **Reduce:** if there is a standalone `.i` or `.ii` file, reduces it with `cvise` on the host.
6. **Report:** gives the result in the session, or mails it.

## Reproducers

| Failure | Check |
|---------|-------|
| ICE or compile error while building glibc, Linux, libgcc or newlib | The failing command on a preprocessed file, run directly with `cc1` or `cc1plus` |
| Testsuite regression | Only the failing tests, never the full testsuite |
| GCC fails to build | `make all-gcc`, or a check on the failing build artifact |

`check.sh` takes the `gcc/` build directory as `$1`:

| Exit code | Meaning |
|-----------|---------|
| 0 | good |
| 1 | bad |
| 2 | can't be tested |

## Which component is at fault

- **Local patches:** the CI applies its own `patches/<tool>/*.patch`. The failure is checked with and without the GCC ones. If it goes away without them, the local patches are investigated instead of upstream GCC.
- **Other repos:** GCC is bisected by default. Another `MANIFEST` repo is bisected only if the good GCC also fails, or if GCC didn't change between the two builds.

## Report contents

- job, good and bad builds, and Jenkins URL
- container image and label
- `MANIFEST` changes
- build phase and exact error, ICE or test difference
- offending commit: `rNN-NNNN-g<hash>`, author, date, subject and files changed
- standalone reproducer and its command
- whether the container and temporary directories were kept

## Requirements

- Docker on the local machine, with access to the job's image
- a Jenkins login and API token that can read job and cloud configuration
- local clones of the source repos, and a ccache directory
- `cvise` on the host, for reducing testcases
- the `gcc-common` directory next to this skill

## Configuration

Settings are in `config.json`. Both scripts accept `--config FILE` to use another file. For `launch-container.sh`, it must be the first argument.

| Key | Meaning |
|-----|---------|
| `jenkins_url`, `jenkins_user` | Jenkins instance and login |
| `jenkins_token_file` | File holding the API token, mode 600 |
| `default_cloud` | Cloud to search if Jenkins lists none (default `Docker Swarm`) |
| `agent_container_glob` | Names of the Jenkins agent containers, which are never touched |
| `mounts` | Host directories to mount: `ccache` (read-write) and `sources` (read-only) |
| `src_dir` | Source clones inside the container |
| `build_dir` | Build directories inside the container |
| `work_dir` | Work directory inside the container; shared scripts go in `<work_dir>/scripts` |
| `build_suffix` | Suffix for build directories |
| `container_prefix` | Prefix for container names |
| `upstream_repos` | Upstream URL per repo, for commits newer than the local clones |
| `delivery` | `interactive` or `mail` |
| `user`, `imap_host`, `imap_port`, `password_file`, `mail_folder`, `mail_to` | IMAP settings for mailed reports |

## Notes

- **Changing paths:** `src_dir` and `build_dir` are passed to the shared scripts as `GCC_SRC_DIR` and `GCC_BUILD_ROOT` when the container is created. After changing either one, recreate the container.
- **Compiler archive:** the shared `gcc-archive` is not used, because Jenkins trees may contain local patches. ccache keeps rebuilds fast.
- **ccache:** run commands in the container with `bash -lc`, so that ccache comes first in `PATH`. Never run `ccache -z`, since the cache is shared.
- **Progress:** each bisection logs to `<work_dir>/<job>-<bad>/progress.log`. The result is the line starting with `RESULT:`.

## Files

| Path | Purpose |
|------|---------|
| `SKILL.md` | Skill definition and procedure |
| `config.json` | Jenkins, container, source and mail settings |
| `scripts/jenkins-fetch.py` | Fetches job details, image, builds, `MANIFEST` diff and logs |
| `scripts/launch-container.sh` | Starts or reuses the bisect container |
| `../gcc-common/container/auto-bisect.sh` | Shared bisection driver |
| `../gcc-common/imap-append.py` | Mails reports |
