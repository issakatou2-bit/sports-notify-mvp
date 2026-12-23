#!/usr/bin/env bash
# 試し通しの間だけ、python と date に「明日の同じ番組の時刻」を見せる（GitHub の中だけで使う）。
# 使い方: bash scripts/rehearsal_clock.sh 20   … 20時間先
# 番組の台本は「今」をいろいろな所で読むので、引数を足して回らずに時計のほうを進める。
set -euo pipefail
HOURS="${1:?何時間先か}"
[[ "$HOURS" =~ ^[0-9]{1,3}$ ]] || { echo "時間は3けたまでの数字で書いてください" >&2; exit 1; }
pip install -q libfaketime
LIB=$(python -c "import pathlib, libfaketime; print(next(pathlib.Path(libfaketime.__file__).parent.rglob('libfaketime*.so*')))")
BIN="$RUNNER_TEMP/rehearsal-bin"
mkdir -p "$BIN"
for NAME in python python3 date; do
  REAL=$(command -v "$NAME")
  printf '#!/usr/bin/env bash\nLD_PRELOAD=%q FAKETIME="+%sh" DONT_FAKE_MONOTONIC=1 exec %q "$@"\n' "$LIB" "$HOURS" "$REAL" > "$BIN/$NAME"
  chmod +x "$BIN/$NAME"
done
echo "$BIN" >> "$GITHUB_PATH"
echo "試し通しの時計：$("$BIN/date" '+%F %T %Z')（本当は $(date '+%F %T')）" | tee -a "$GITHUB_STEP_SUMMARY"
