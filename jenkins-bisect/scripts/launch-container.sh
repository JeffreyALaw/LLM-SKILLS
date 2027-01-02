#!/bin/bash
# Launch (or reuse) a bisect container using the Jenkins job's Docker image,
# with the mounts and the source, build and work dirs from config.json.
#
# Usage: launch-container.sh [--config FILE] <container-name> <docker-image>
set -euo pipefail

SKILL_DIR=$(cd "$(dirname "$0")/.." && pwd)
CONFIG=$SKILL_DIR/config.json
if [ "${1:-}" = "--config" ]; then
  CONFIG=$2
  shift 2
fi

if [ $# -lt 2 ]; then
  echo "Usage: $0 [--config FILE] <container-name> <docker-image>" >&2
  exit 2
fi

NAME=$1
IMAGE=$2
COMMON_CONTAINER=$(cd "$SKILL_DIR/../gcc-common/container" && pwd)

# Prints SRC_DIR, BUILD_DIR, WORK_DIR and one MOUNT line per mount (docker -v argument).
cfg=$(python3 -I - "$CONFIG" <<'EOF'
import json, os, sys
path = sys.argv[1]
try:
    c = json.load(open(path))
except FileNotFoundError:
    sys.exit(f"{path}: missing; create config.json for this skill")
missing = [k for k in ("mounts", "src_dir", "build_dir", "work_dir") if k not in c]
if missing:
    sys.exit(f"{path}: missing key(s): {', '.join(missing)}")
print("SRC_DIR", c["src_dir"])
print("BUILD_DIR", c["build_dir"])
print("WORK_DIR", c["work_dir"])
for m in c["mounts"]:
    print("MOUNT", f"{os.path.expanduser(m['host'])}:{m['container']}" + (":ro" if m.get("ro") else ""))
EOF
)
SRC_DIR=$(awk '$1 == "SRC_DIR" {print $2}' <<<"$cfg")
BUILD_DIR=$(awk '$1 == "BUILD_DIR" {print $2}' <<<"$cfg")
WORK_DIR=$(awk '$1 == "WORK_DIR" {print $2}' <<<"$cfg")
MOUNTS=()
while read -r key val; do
  [ "$key" = MOUNT ] && MOUNTS+=(-v "$val")
done <<<"$cfg"

if docker ps -a --format '{{.Names}}' | grep -qx "$NAME"; then
  state=$(docker inspect -f '{{.State.Running}}' "$NAME")
  if [ "$state" != "true" ]; then
    docker start "$NAME" >/dev/null
  fi
  echo "Reusing container $NAME (image: $(docker inspect -f '{{.Config.Image}}' "$NAME"))"
else
  # The shared gcc-common scripts read these two variables.
  docker run -dit --name "$NAME" -e GCC_SRC_DIR="$SRC_DIR" -e GCC_BUILD_ROOT="$BUILD_DIR" "${MOUNTS[@]}" "$IMAGE" /bin/bash >/dev/null
  echo "Started container $NAME from $IMAGE"
fi

docker exec "$NAME" bash -lc "
  grep -q /usr/lib/ccache /root/.profile 2>/dev/null || echo 'export PATH=/usr/lib/ccache:\$PATH' >> /root/.profile
  grep -q /usr/lib/ccache /root/.bashrc  2>/dev/null || echo 'export PATH=/usr/lib/ccache:\$PATH' >> /root/.bashrc
  git config --global --add safe.directory '*'
  mkdir -p '$SRC_DIR' '$BUILD_DIR' '$WORK_DIR/scripts'
"

docker cp "$COMMON_CONTAINER/." "$NAME:$WORK_DIR/scripts/"
docker exec "$NAME" bash -lc "chmod +x '$WORK_DIR'/scripts/*.sh"
