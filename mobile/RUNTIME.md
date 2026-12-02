# Offline calculation runtime

The native app embeds the existing Python calculation source and a pinned Pyodide runtime. A module Web Worker keeps numerical calculations off the UI thread. It starts no Python HTTP server and uses no CDN at app runtime.

## Rebuild

From this directory, run `npm ci`, then `npm run build`. The wrapper uses `python` on Windows and `python3` elsewhere; `PYTHON` can select an explicit Python 3.10+ executable. Host Python uses only the standard library. The first build downloads exactly the packages and font recorded in `runtime-lock.json`, checks each SHA-256, and copies them into `public/runtime`, `public/fonts`, and `public/licenses`. Subsequent builds reuse verified local assets. `python3 scripts/bundle_runtime.py --refresh-lock` is an explicit dependency-maintenance operation; it is not part of ordinary builds.

`public/python-source.zip` contains the calculation packages, public databases/examples, bridge source, GPL license, and notices. ZIP timestamps/order are fixed. `public/runtime-manifest.json` records the source archive hash, upstream base commit/tree, and hashes and sizes of every packaged runtime asset. Generated runtime assets are excluded from Git; `runtime-lock.json`, npm lock, source, and build scripts are tracked. The binary must be distributed with the corresponding source and notices.

## Worker protocol

Create `new Worker(new URL('worker.js', document.baseURI), {type: 'module'})`. Send `{id, action, payload}`. The reply is `{id, ok, action, result, files, stdout, warnings, error?}` with no extra result wrapper. `init` starts the runtime. `catalog` lists the actual local actions and editable examples without loading numerical libraries. Progress events are `{type:'progress', message}`.

Requests are serialized. User projects and generated reports live in `/mobilefs`, backed by IndexedDB/IDBFS. A response is returned only after persistence completes; storage failure is an error. Cancel by terminating the worker and starting a new one. Completed saved files are restored on startup. Native export/share uses the Capacitor filesystem/share plugins in the UI.

Numerical libraries load from installation assets only when needed. The worker rejects fetches whose scheme/host differ from its own asset origin. No external dependency-download fallback is used. The Node test replaces all fetches with errors and reads the exact packaged assets from disk.

## Verification

`npm run test:runtime` checks runtime startup and catalogue. `npm run test:coverage` runs every exposed example with a 60-second independent worker deadline per request (600 seconds for the finite-Coss PSFB solver), records a timeout as unverified, then continues. `node scripts/test-runtime.mjs --catalog-sweep` runs every exposed example without a time limit through the same engine as the WebView and emits JSON result summaries. An optional JSON file containing request objects can be supplied instead. The browser tests additionally cover worker persistence, narrow-screen UI, reports, and blocked external network requests. A WebView or physical phone test is a separate evidence level from the Node tests.

## Boundaries

The application retains each engineering model's domain limits and unknown loss items. A numerical result is not a physical measurement. Host executables and shared libraries such as gcc/ngspice are not present: generating C99/netlists does not imply compilation or switching simulation succeeded. Qt desktop windows, hardware/instrument connections, remote MCP services, and online update checks are outside the offline numerical runtime.

PDF generation (`fpdf2`), spreadsheets (`openpyxl`), and PDF text extraction (`pdfminer.six`) are packaged locally. `pdfplumber`'s native `pypdfium2` page renderer is not available in the selected official Pyodide distribution; the mobile catalogue must not claim that renderer runs. Noto Sans SC is bundled under the SIL Open Font License for Chinese report metadata.

Official references: [Pyodide deployment](https://pyodide.org/en/stable/usage/downloading-and-deploying.html), [module workers](https://pyodide.org/en/stable/usage/webworker.html), [loading custom Python code](https://pyodide.org/en/stable/usage/loading-custom-python-code.html), [Capacitor](https://capacitorjs.com/docs).
