#!/bin/sh
# build_all.sh FIRAGO_TTF_DIR [WORDS.tsv]
# Builds every weight of FiraGO Biscop, Roman and Italic (TTF and WOFF2), from the
# upstream FiraGO 1.001 TTFs (github.com/bBoxType/FiraGO, Fonts/FiraGO_TTF_1001, which holds
# Roman/ and Italic/) into fonts/ and fonts/woff2/, and, given a word list (corpus_uxlc.py,
# corpus_mam.py), runs collide.py on each into reports/.
# Needs Python 3.12 with the packages of requirements.txt; PYTHON names the interpreter.
here="$(cd "$(dirname "$0")" && pwd)"
py="${PYTHON:-python3}"
src="$1"; words="$2"; out="$here/fonts"
mkdir -p "$out/woff2" "$here/reports"
for f in "$src"/Roman/FiraGO-*.ttf "$src"/Italic/FiraGO-*.ttf; do
  n=$(basename "$f" .ttf | sed 's/FiraGO-/FiraGOBiscop-/')
  "$py" "$here/build.py" "$f" "$out/$n.ttf" 2>/dev/null | tail -1
  "$py" -c "import sys;from fontTools.ttLib import TTFont;f=TTFont(sys.argv[1]);f.flavor='woff2';f.save(sys.argv[2])" "$out/$n.ttf" "$out/woff2/$n.woff2"
  if [ -n "$words" ]; then "$py" "$here/collide.py" "$out/$n.ttf" "$words" "$here/reports/collide_$n.tsv" | tail -1; fi
done
