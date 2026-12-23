# Container and builds

## Setup

- On the local machine, `docker run -dit --name <container_name>`, one `-v
  <host>:<container>[:ro]` per entry in `mounts`, `<docker_image> /bin/bash`.
- Copy each repo in `repos` from the `sources` mount to `src_dir` (`cp -a`,
  in parallel), `chown -R <container_user>` the copies (git refuses
  foreign-owned repos), then `git checkout -- .` and `git pull --ff-only` on
  the configured branch. Never clone: copies are much faster.
- Check out `baseline.commit` in `gcc` only; the other clones stay on their
  branch.
- Apply the patch to that gcc tree with `git apply --index` (the Sashiko
  message body works as the patch). Patches pasted by the user have lost their
  tabs: `git apply --ignore-whitespace --recount --index`. Say which commit it
  was applied on (no baseline: today's trunk).
- Reuse an existing container only if nothing (no build, no test) runs in it.
  Then use a separate worktree (`<src_dir>/gcc-<patchset>`) and build
  directory, and say in the summary what state the worktree is left in.
- Missing package with `install_packages: false`: don't install it; tell the
  user.
- Never use anything in `forbidden_paths`.
- With `keep_container`, leave the container running at the end.

## Environment

New container, before any compile: run `container_setup` in order, then
`container_check`, and show its output. Run every command with `docker exec
<c> <shell> '...'`. Never clear or zero a cache (`ccache -C`, `-z`) that a
mount shares.

## Builds

- `make -j<cores> -l<cores>`, so concurrent builds share the machine without
  being artificially limited.
- Need a particular gcc revision? Look in the `archive` mount first: an
  archived `cc1`/`cc1plus` (zstd) avoids a build.
- Build only what the test needs: for a compile-time failure just the
  compiler (`make all-gcc`), no binutils, newlib or libgcc.
- No `--enable-checking` unless asked: trunk's default already has the
  checking asserts.

### Cross builds

These rules are for crosses only. Native builds are not yet defined: ask.

Configure binutils, gcc and newlib with the **same `--prefix`**. Build and
install in this order, so target code can be linked and run on a simulator if
there is one:

1. binutils-gdb: build, install.
2. gcc: only `make all-gcc all-target-libgcc`, then `make install-gcc
   install-target-libgcc` (not a full build).
3. newlib-cygwin: build, install.
