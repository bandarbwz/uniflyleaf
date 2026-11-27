# Offline Arabic lexical resources

These resources help distinguish ordinary written Arabic from possible personal names in model-authored text. They contain general linguistic data. They carry no university policies or student information and never enter retrieval or provider prompts. Names are a conservative exclusion signal. A lexical match alone cannot establish anonymity.

| Asset | Source and transformation | License |
| --- | --- | --- |
| `ar-common.txt.gz` | 290,116 common orthographic forms from the [Unicode Inflection Arabic lexicon](https://github.com/unicode-org/inflection/blob/efdfdc980e1b0e310b04e864f3156a409e069daf/resources/org/unicode/inflection/dictionary/dictionary_ar.lst). Selected common parts of speech, omitted proper-name readings, removed diacritics, normalized initial alif variants and deduplicated forms. The source file identifies its lexical data as CC0. Upstream SHA-256 `a6cb3732549e1da4f81c0904359898d180c09f0f0dcc3439afb979f6ad3e7724`. | [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/) |
| `ar-lemmas.txt.gz` | 94,891 additional non-name word forms from English Wiktionary contributors' Arabic entries, processed by [Kaikki / Wiktextract](https://kaikki.org/dictionary/Arabic/). Selected common parts of speech and additional written inflections, removed diacritics, normalized alif, and deduplicated against the common-form asset. Input compressed JSONL SHA-256 `b833fc5017d51a7ef1edf428272067b112281d9a79150d1f2ac7646b178065a3`. | [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) |
| `ar-names.txt` | 2,402 single-word spellings. Combines Unicode proper names, Wiktionary's explicitly marked personal names and category membership, and Arabic Wikipedia contributors' public categories for given names and surnames. Removed diacritics, normalized alif, stripped page-title disambiguators and deduplicated. Source categories include [male names](https://en.wiktionary.org/wiki/Category:Arabic_male_given_names), [female names](https://en.wiktionary.org/wiki/Category:Arabic_female_given_names), [surnames](https://en.wiktionary.org/wiki/Category:Arabic_surnames), [Arabic female names](https://ar.wikipedia.org/wiki/تصنيف:أسماء_إناث_عربية), [Arabic male names](https://ar.wikipedia.org/wiki/تصنيف:أسماء_ذكور_عربية), [Arabic surnames](https://ar.wikipedia.org/wiki/تصنيف:ألقاب_عربية), and [nisbas](https://ar.wikipedia.org/wiki/تصنيف:ألقاب_النسب). | [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) for this adapted compilation |

The bundled snapshot was prepared on 26 November 2026. Runtime reads only these local files. Arabic forms preserve the distinction between ي and ى.


## Offline English lexical resources

The English snapshots are general public-language data, used only by the privacy
screen. They contain no university knowledge base documents or student records.
The application verifies their uncompressed SHA-256 and size and never reads an
operating-system dictionary. Named-person, contact, structural, institutional
context, and authorization checks are independent of dictionary membership.

Both lists are from the share/dict directory of [FreeBSD src, revision
833d39bd2e38421a14ea489a956261a0fa993fbc](https://github.com/freebsd/freebsd-src/tree/833d39bd2e38421a14ea489a956261a0fa993fbc/share/dict).
See [the upstream dictionary notice](https://github.com/freebsd/freebsd-src/blob/833d39bd2e38421a14ea489a956261a0fa993fbc/share/dict/README)
and the accompanying [FreeBSD distribution notice](FREEBSD-DICTIONARY-LICENSE.txt).
One lowercased ASCII word per line, deduplicated, sorted, and compressed with gzip
without a source timestamp. The common list accepts only lowercase source words,
as did the previous system dictionary reader. The name list accepts both cases
before normalization.

| Asset | Upstream file and SHA-256 of original bytes | Uncompressed snapshot SHA-256 |
| --- | --- | --- |
| en-common.txt.gz | web2: 4240ed1b31a0e2f0ae9a475012d310bfffbd348a75401b760d60f3f623190f4e | 46540e2036ec120133de1c147b992e77dfd022517b73650854e7b945374cd1d4 |
| en-names.txt.gz | propernames: 626d634b40b1ad9257d0e4f16e155ea87d258dd458e9ccf94fb84bb1b63e585a | c3424103f5f82400d78142683cfb038276231c552909608a9dac9aec42d11e97 |
