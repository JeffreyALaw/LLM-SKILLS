# The gcc-md-review container

All review work runs in the container named by `container` in `config.json`, through `docker exec <c> bash -lc '...'`: the GCC tree, the lint pass, cross builds and test runs. Inside it:

- GCC tree: `/home/jlaw/src/gcc` (full clone, updated to trunk before each review)
- work dir: `/home/jlaw/test/mdreview/` (scripts in `scripts/`, testcases and dumps in `<target>/`)
- crosses: `/home/jlaw/build/<target>-mdreview/gcc/`

## Creating it

If the container does not exist, tell the user what this does (base image about 3.6G if missing, gcc clone about 2.8G, one cross build per target) and get a go. Then:

1. Image: use `docker_image` from `config.json` if it exists. Otherwise build it from the shared `gcc-common/docker/` (Debian trixie, works on x86_64 and aarch64 hosts):
   ```bash
   docker build -t <image> ~/.claude/skills/gcc-common/docker
   ```
2. Start it:
   ```bash
   docker run -dit --name <c> <image> /bin/bash
   docker exec <c> bash -lc 'ccache -M 50G; mkdir -p /home/jlaw/src /home/jlaw/build /home/jlaw/test/mdreview/scripts'
   ```
3. GCC sources. If another GCC container on the host already has a full clone (for example `gcc-triage`), copy it, since that is much faster than cloning:
   ```bash
   docker exec <other> tar -C /home/jlaw/src -cf - gcc | docker exec -i <c> tar -C /home/jlaw/src -xf -
   ```
   Otherwise clone it in full from `https://gcc.gnu.org/git/gcc.git`. Then run `git config --global --add safe.directory /home/jlaw/src/gcc`.
4. Scripts: copy the shared container scripts and the lint script in:
   ```bash
   docker cp ~/.claude/skills/gcc-common/container/. <c>:/home/jlaw/test/mdreview/scripts/
   docker cp <this skill's directory>/scripts/md_lint.py <c>:/home/jlaw/test/mdreview/scripts/
   docker exec <c> bash -lc 'chmod +x /home/jlaw/test/mdreview/scripts/*'
   ```

Do not use `dead-bugs-setup`: it needs an x86_64 host and sets up the dead-bugs queue, which this skill does not use.

## Each review

1. Start the container if it is stopped, and update the tree: `git -C /home/jlaw/src/gcc pull -q --ff-only`. Report the commit reviewed.
2. Recopy `md_lint.py` if the skill's copy is newer.
3. Build or update the target's cross when a finding needs reproducing (it takes a while: run it in the background):
   ```bash
   docker exec <c> bash -lc 'GCC_SRC_TREE=/home/jlaw/src/gcc GCC_BUILD_SUFFIX=mdreview GCC_WORK_DIR=/home/jlaw/test/mdreview /home/jlaw/test/mdreview/scripts/build-cross.sh <target>'
   ```
   It configures once and reruns `make all-gcc` on later calls.
