# FiraGO Biscop

*Version "Biscop 0.6" (2026-12-07; until 0.3 the family was "FiraGO Biblical Hebrew") on FiraGO 1.001, upstream commit `5bbcb9d` of github.com/bBoxType/FiraGO.*

A fork of FiraGO (bBox Type; SIL Open Font License 1.1, `OFL.txt`) made for the
Biscop.org library of Bibles, Church Fathers and Bible dictionaries. Its Hebrew
can set the Masoretic Text: every point and accent in any biblical combination,
placed without collision. The outlines are FiraGO's; what is new is the layout
of the script `hebr`, a handful of derived glyphs, the critical signs of
the Greek New Testament (§3, 13), the letters of transliteration (§3, 14) and
a Coptic alphabet with its marks (§3, 15, 16). Latin, Greek, Arabic and the rest are
otherwise untouched: the fonts are the whole of FiraGO, not a Hebrew subset.

Guides: the *SBL Hebrew Font User Manual* 1.5x and the documentation of
*Taamey D Web* (bdenckla, MAM-basics). Test corpora: the UXLC
(the `Books` folder of tanach.us's `Tanach.xml.zip`, UXLC 2.6) and MAM (`MAM-simple/json-vtrad-mam` of
github.com/bdenckla/MAM-basics).

## 1. What is here

| | |
|---|---|
| `build.py` | the build: one upstream FiraGO TTF in, one fork TTF out. Everything is computed from the font's own outlines and anchors, so one script serves all weights. `--fea` writes the generated feature file. |
| `build_all.sh` | all thirty fonts (fifteen weights, Roman and Italic), TTF and WOFF2, with the collision check |
| `collide.py` | shapes every word with HarfBuzz, rasterises each glyph and reports marks that touch (hard) or come within 10 units (near) of another mark or a letter |
| `engines.py` | shapes every word with HarfBuzz's own shaper and with CoreText (on a Mac) and reports where glyphs or positions differ |
| `corpus_uxlc.py`, `corpus_mam.py` | word and verse lists from the two corpora |
| `proof_cases.txt`, `proofs/` | the hard cases, rendered in the fork and in upstream FiraGO |
| `fonts/`, `fonts/woff2/` | the built family, `FiraGOBiscop-{Weight}.ttf` |
| `reports/` | `collide_*.tsv` and `engines_*.tsv` for each font; `collide_firago_upstream.tsv` for FiraGO itself |

Rebuild: clone github.com/bBoxType/FiraGO, then
`sh build_all.sh …/Fonts/FiraGO_TTF_1001 words.tsv`
(Python 3.12 with fonttools, brotli, skia-pathops, uharfbuzz, freetype-py, numpy).

## 2. What FiraGO lacked

FiraGO has a glyph for every character of U+0591–05C7 and an anchor for each
on every letter, but attaches marks one at a time: two marks under a letter are
printed on top of each other, and nothing moves for a narrow letter, a
descender, a lamed or a neighbour. On the UXLC's 113,054 distinct words
upstream FiraGO Regular has 1,999 colliding pairs of 118 kinds. Its Hebrew
`ccmp` also turned letter + point into the presentation forms (FB2A …), which
hides the points from positioning; the fork removes that.

## 3. What the fork does

1. **Marks below** are set right to left in the order of the text, the group
   centred on the letter's own anchor; a letter too narrow for its group is
   widened; beside a descender (final kaf, nun, pe, tsadi, qof) the group keeps
   to its side. Prepositive yetiv and dehi stand before the letter.
2. **Marks above** likewise; holam keeps its place at the letter's left
   shoulder, and accents keep clear of it, of the shin and sin dots and of
   lamed's ascender. On a vav, holam (`U+05B9`, holam male) stands over the
   vav; holam haser (`U+05BA`, vav haluma: `מִצְוֺת`, `עָוֺן`) stands at its
   left corner. Prepositive telisha
   gedola and postpositive pashta, zarqa/tsinnor, segolta, telisha qetana stand
   at the letter's edge; a repeated one inside the word (the stress helper,
   `הַמֶּ֙לֶךְ֙`, `לְ֠בַ֠ד`) is centred on its letter.
3. **Meteg**: left of the vowel (vowel + meteg, the default), right
   (meteg + CGJ + vowel), medial in a hataf (hataf + ZWJ + meteg).
4. **Rafe** with accents: the accents go above it.
5. **Yerushalaim**: `לַ͏ִם`, `לָ͏ְמָה` (vowel, CGJ U+034F, hiriq or sheva; also
   without the CGJ where the shaper keeps the order): the orphan vowel stands
   under the gap after the lamed, accents between.
6. **Furtive patah** under final het, ayin, he: shifted right.
7. **Holam haser before a quiescent alef** (`רֹאשׁ`, `בֹּא`) floats toward the
   alef.
8. **Puncta extraordinaria** U+05C4, U+05C5: outside every other mark.
9. **Masora circle** U+05AF: over a letter; CGJ + circle sets it between two
   letters; it also sits on maqaf and space.
10. **Nun hafukha** U+05C6, paseq, sof pasuq, and for transcription the
    combining dot, ring, diaeresis and stroke (U+0307, U+030A, U+0308, U+0336)
    and U+25E6 on Hebrew letters.
11. **Qamats qatan** U+05C7: FiraGO's own glyph. **Atnah hafukh** U+05A2 and
    **yerah ben yomo** U+05AA are one shape in FiraGO (an etnahta upside down);
    the fork keeps that for atnah hafukh and redraws yerah ben yomo as a U, in
    the same weight.
12. **U+05C8 (sheva na) and U+05C9 (dagesh hazaq)**, which the Taamey D
    documentation gives for Unicode 18: provisional glyphs (a larger sheva, a
    larger dagesh). Their code points were not checked against the Unicode
    Standard itself.

13. **Critical signs** (0.3): U+2E00–2E0D, the signs of the Nestle-Aland and
    SBL Greek New Testaments (⸀ ⸁ ⸂ ⸃ ⸄ ⸅ ⸆ ⸇ ⸈ ⸉ ⸊ ⸋ ⸌ ⸍), and the double
    square brackets U+27E6, 27E7 (the same glyphs serve U+301A, 301B). FiraGO
    has none. They are drawn by the build from the font's own square bracket
    and cap height, so every weight and the Italics have them; the shapes
    follow the SBLGNT's print and Helvetica's set (`proofs/apparatus_signs.png`).

14. **Transliteration** (0.4), all made from FiraGO's outlines and set by its
    own anchors: prime and double prime (U+2032, 2033); ḳ Ḳ ḫ Ḫ ḇ Ḇ ḵ Ḵ ẖ ḩ Ḩ
    ḁ Ḁ ṃ Ṃ ḗ Ḗ; the right half ring ʾ (U+02BE), the reversed comma ʽ (U+02BD,
    also at U+201B), the centred half rings (U+02D2, 02D3); and four combining
    marks, U+0314, 032E, 0351, 0357, which attach as FiraGO's own marks do.
    The new letters kern as their base letters (`proofs/transliteration.png`).

15. **Coptic** (0.5): the alphabet U+2C80–2CB1, the seven Demotic letters
    U+03E2–03EF and the kai sign U+2CE4. Coptic is written in Greek uncials and
    its small letters are small capitals, so 47 of the 65 glyphs are FiraGO's
    own Greek and Cyrillic capitals and small capitals (Є for eie, the lunate
    sigma for sima, Cyrillic omega for oou, stigma for sou, ezh for ksi, the
    figure two for hori, Ч for fei, б and σ for shima); ro, ua, psi and fei
    have their stems lengthened below the line; alfa, laula, mi, shei, khei,
    gangia and dei are drawn in strokes by the build (`coptic`), after the
    forms of Noto Sans Coptic. The overline U+0305 and the jinkim U+0300
    attach by the anchors of the letters' sources (`proofs/coptic.png`).

16. **Coptic marks** (0.6), after a study of the Antinoou font (M. Everson and
    the IACS, 1.006), the font in which Coptic scholarship is set. Antinoou has
    no mark positioning: one ligature table of 6,303 entries turns each letter
    with its marks into a precomposed glyph (every letter with U+0300, 0301,
    0302, 0304, 0305, 0307, 0308, 0323, FE24–FE26, each also with the dot below
    in either order; 54 letters with U+033F; eta with the breathings), and its
    overlines are as wide as their letter, so that they meet over a word. The
    fork gives the same by rule (`coptic_marks`): U+0305, U+033F and the
    joining overlines U+FE24–FE26 on a Coptic letter become a bar of that
    letter's width (`ccmp`, for `DFLT` and the new script `copt`; other marks
    between are passed over), at one height for small letters and one for
    capitals, higher over a tall letter; the breathings U+2CF0, U+2CF1, the ni
    stroke U+2CEF and the double circumflex U+1DCD are drawn; hori takes
    marks; the other marks attach by FiraGO's anchors and stack by its own
    rules (`proofs/coptic_marks.png`; `proofs/coptic_compare.png` sets the
    alphabet beside Noto Sans Coptic, Antinoou and Cardo).
    Not included, and in Antinoou: the Old Coptic, dialect and Old Nubian
    letters U+2CB2–2CE3, 2CEB–2CEE, 2CF2, 2CF3; the symbols U+2CE5–2CEA; the
    punctuation U+2CF9–2CFF; Antinoou's two ligatures of abbreviation (pi with
    shima-sima, tau-ro with o); U+0486 on Latin I.

Encoding expected: the order of SBL Hebrew's manual (letter, shin/sin dot,
dagesh, rafe, vowels, meteg, accents). HarfBuzz reorders marks by a modified
combining class in any case, so most other orders give the same result; CGJ is
what holds an order that matters.

## 4. Checked, and not

1. `collide.py` on every distinct word of the UXLC and MAM (148,918) in all
   thirty fonts: no pair touching and none within 10 units. Regular also on
   the UXLC's 23,213 whole verses (marks against the neighbouring word): none.
2. `engines.py` on the same words in all thirty fonts: CoreText (the engine of
   Safari, of every browser on iOS, and of macOS applications), reached through
   `hb-shape --shaper=coretext` on macOS 27, gives the same glyphs in the same
   places as HarfBuzz for all but three words: two in MAM that have a ZWJ
   between an accent and a vowel, and Ps 27:13's `לׅׄוּלֵׅׄ֗אׅׄ`, where the positions
   were compared by hand and agree. To get there the layout widens a letter
   before its marks are attached and shifts a group's first mark before the
   others are chained to it, because CoreText does not carry a later movement
   of a letter or a mark to what is attached to it, and HarfBuzz does.
3. Coptic (0.6): `engines.py` on `coptic_words.tsv` (each of the 64 letters with
   each mark and pair of marks that Antinoou provides for, and eight words;
   1,416 sequences) in all thirty fonts: the same in both engines but for the
   64 sequences that have the overline before the dot below, where the two
   engines list the marks in a different order and set them in the same
   places. The shapes were judged by eye against Noto Sans Coptic and Antinoou
   in Regular and Italic only, and not against a printed Coptic text.
4. Not tested: Safari itself (it normalises text before CoreText sees it),
   DirectWrite/Uniscribe (Windows, Word), and Word on the Mac.
5. The checker does not test dagesh, shin and sin dots against their own
   letter, and it cannot judge whether a placement is the right one, only that
   nothing touches. The proofs were read by eye at one size, Regular chiefly.
6. The Italics: FiraGO's Hebrew italic is a sloped Hebrew. The same build
   serves it; it was checked by the two programs and one proof sheet only.
7. Vertical extent: three stacked things (rafe + accent, accent + upper
   punctum) rise above FiraGO's line height; set the line spacing at 1.6 or more
   for pointed text.

## 5. Not done

1. Taamey D's stylistic sets ss01–03 (other shapes of qamats qatan) and its
   "top meteg" for the dehi stress helper.
2. Dual cantillation of the Decalogue is set as encoded (both accents on the
   letter); no special arrangement.
3. New drawings: the yerah ben yomo, the critical signs and seven Coptic
   letters (in capital and small); the transliteration letters are composed; the medial-meteg hatafs, the
   stress-helper forms and the other new marks are composed or scaled from
   FiraGO's outlines.
4. Kerning between pointed words is FiraGO's; a mark group wider than its
   letter widens the letter rather than overhanging the neighbour.

5. The other characters of the Biscop.org library that FiraGO lacks
   (`reports/biscop_library_missing_chars.tsv`, as it stood before 0.3):
   Fraktur sigla, Syriac, a few symbols.

## 6. Licence

The fonts: SIL OFL 1.1 (`OFL.txt`), as FiraGO. The scripts: MIT (`LICENSE`). FiraGO's `OFL.txt` declares no Reserved Font Name, but
the fork is still named apart ("FiraGO Biscop") so that it is not mistaken for
the original. Copyright in the outlines: bBox Type GmbH / Carrois Corporate
and HERE Europe B.V.
