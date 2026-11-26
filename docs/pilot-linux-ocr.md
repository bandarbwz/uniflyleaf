# Private Knowledge Base OCR

OCR is optional and local to the backend. It suggests text for an authorized editor to review. It does not publish, send a file to an AI provider, or change a source. The existing correction and publication actions still require explicit review, a matching draft revision, and tenant authorization. A scanned PDF is processed one requested physical page at a time.

## macOS

Set `PILOT_LOCAL_OCR=1` for the existing Apple Vision worker. Its explicit offline build and verified worker attachment are unchanged. If OCR is unavailable, the editor can still enter verified text manually.

## Linux

Use OS-managed `tesseract-ocr`, `tesseract-ocr-eng`, `poppler-utils`, and `libseccomp2` packages in the eventual backend runtime image. The application requires root-owned, non-writable executables at `/usr/bin/tesseract` and `/usr/bin/pdftoppm`; binaries are not fetched or installed at application start. Enable with `PILOT_LOCAL_OCR=1` only after preparing these dependencies. Linux uses English recognition; retain reviewed manual transcription for other languages. The existing macOS language selection is unchanged.

The worker starts in a separate process with a scrubbed environment. The optional scanned-PDF step selects one page through stdin and bounds the raster size. Both paths normalize a bounded raster and send only that image to Tesseract. The Linux seccomp filter denies network syscalls, including `io_uring` as an alternate path, before reading the original. Outputs, CPU time, memory, and process wall time are bounded. A missing dependency, denied filter, malformed input, or timeout fails closed with a manual-review message. Do not disable the filter to work around an incompatible Linux runtime.

The current Render Python setup does not itself promise these OS packages. Keep OCR off until the future Render build/runtime image includes them and the actual environment passes the network-denial and scanned-PDF OCR preflight. This setup does not require a new service or external OCR account. Close the OCR gate by leaving `PILOT_LOCAL_OCR` unset if the dependencies or isolation cannot be established.

## Checks

`backend/tests/test_pilot_ocr_linux.py` exercises worker argument and environment boundaries, single-page selection, raster normalization, sanitized process errors, and failure before reading source bytes when the network filter is unavailable. The existing OCR API tests additionally enforce editor authorization and review. Two Linux-only cases verify actual seccomp denial and actual Tesseract/Poppler recognition of synthetic test data. Do not count skipped Linux-native cases as a verified Render capability.
