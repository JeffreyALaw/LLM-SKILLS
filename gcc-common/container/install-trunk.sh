#!/bin/bash -l
# install-trunk.sh: build the latest trunk natively (c,c++,fortran + target
# libs: libstdc++, libgomp, libgfortran) and install into the container's
# /usr/local as gcc-N/g++-N/gfortran-N (N from gcc/BASE-VER, e.g. 17).
# The suffix is deliberate: a plain /usr/local/bin/gcc would become the host
# compiler behind ccache. Runtime libs are in /usr/local/lib64, not in
# ld.so.conf: link with -Wl,-rpath,/usr/local/lib64.
set -eu
G=${GCC_REPO:-/home/jlaw/src/gcc}
W=${GCC_TRUNK_WORKTREE:-/home/jlaw/src/gcc-trunk-install}
B=${GCC_TRUNK_BUILD:-/home/jlaw/build/trunk-install}
j=$(lscpu -p=core,socket | grep -v '^#' | sort -u | wc -l)
git -C "$G" fetch -q origin master
if [ -d "$W" ]; then git -C "$W" checkout -q --detach origin/master
else git -C "$G" worktree add -q --detach "$W" origin/master; fi
git -C "$W" log -1 --format='trunk %h %cd'
ver=$(cut -d. -f1 "$W/gcc/BASE-VER")
mkdir -p "$B" && cd "$B"
[ -f Makefile ] || "$W/configure" --prefix=/usr/local --program-suffix="-$ver" \
  --enable-languages=c,c++,fortran --disable-multilib --disable-bootstrap \
  --without-isl --disable-nls CFLAGS=-O2 CXXFLAGS=-O2 > configure.log 2>&1
make -j"$j" -l"$j" > make.log 2>&1
make install > install.log 2>&1
"/usr/local/bin/gcc-$ver" --version | head -1
