# Contributing

Bug reports, corpus cases and host apps for other input components are welcome.
[AGENTS.md](AGENTS.md) explains how to build and test.

## Add a case

Add it to `src/imetape/corpus.json`. Write the expected text by hand; do not copy it
from the output of a program. If more than one result is right, list each under
`accept` with the name of the design choice.

## Contribute a real capture

All built-in input is synthetic. Recordings of real input methods would make the
tests better. To make one:

1. Open the terminal you normally use and turn your input method on.
2. Run, with your own tool and versions:

   ```sh
   imetape record 'chào' --tool 'OpenKey 2.0.5, macOS 27.2, Terminal.app' -o chao.json
   ```

3. Type exactly the sample text and press Enter.
4. Check it: `imetape run --tape chao.json --case vi-word-chao --expect-regex 'RESULT=(.*)' --decode json -- python3 examples/reference/line_input.py`
5. Open the file, read it, and attach it to an issue or a pull request.

Keep it safe:

- **Type only the sample text. Never type passwords, names, messages or other
  private text.** `record` saves nothing if the keys do not spell the sample text,
  but the bytes include every correction you made, so read the preview and the file
  first. Recording stops at the first Enter; what follows is dropped.
- Record it yourself. Do not copy captures from other projects unless their licence
  clearly allows it, and then name the source and the licence.
- By contributing you agree to publish the capture under the MIT licence.

A capture shows the reads that `record` received. The terminal, the system and the
speed of the machine all affect how bytes are grouped.

## Report results about other projects

Before you call a component faulty, check that your host app is not the cause, run
the reference app with the same options, and name the exact versions.
