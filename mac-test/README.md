# Mac test: what to do next

Temporary branch for testing macOS support. Not a release, never merged; it will be deleted afterwards.

## Now: step 1, read-only check
Leave two or three agy sessions open. In Terminal (not in agy), in this repository's folder:

    /Library/Developer/CommandLineTools/usr/bin/python3 -I mac-test/mac-probe.py

It only reads, apart from a temporary folder that it deletes. It shows counts, yes/no answers, process numbers and the Python path.
Send a photo of the output. Don't commit or push anything from the Mac.
