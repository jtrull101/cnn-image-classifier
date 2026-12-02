# Stop `make install-playwright` hiding failures

Goal: a failed download or extraction of Chromium's system libraries fails the target.

- [x] Failing tests: the libraries are copied, a failed download fails the target, and without `apt-get` it says what to do.
- [x] The library step runs only where `apt-get` exists and stops on the first error; the `|| true` and `2>/dev/null` are gone.
- [x] Downloads and extraction use their own directories, not `/tmp` itself.

Decisions:

- Where `apt-get` is missing, the target prints that the libraries are the user's to install instead of failing, since the browser itself installed.
- `libasound2t64` is the Ubuntu 24.04 name. On Debian 12 the download now fails, where it used to be skipped silently; set `PLAYWRIGHT_PACKAGES` there.
