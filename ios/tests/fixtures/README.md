# iOS offline fixtures

The replay directory preserves only frames exercised by the test suite and offline MXU smoke check.
Player headers and balances are redacted where present without changing frame dimensions; images
are saved without device metadata. Original device recordings and reports are not test inputs.
The JobSet in the jobsets folder is a synthetic, deliberately non-playable DSL fixture for
compile, binding and stock tests; it contains no real account or personal strategy, and is not packaged.

The courtyard share fixtures retain only the app chooser controls, reward modal,
and the bottom of the returnable share preview. No coordinates are copied from
other apps' recipient screens, and no nickname, level ID, creation time or QR
code is copied. The success dialog did not survive as an original frame; the
corresponding replay data preserves its real RC.5 OCR/touch boxes, not pixels.
