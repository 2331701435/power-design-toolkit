# Offline calculation bridge

`mobile_bridge.catalog()` returns the actual action and example registry without importing numerical or GUI packages. `dispatch(request)` and `dispatch_json(request_json)` invoke the existing Python kernels directly. Requests use SI units and a whitelisted `action`; no shell, HTTP server or Qt application is started.

Response contract:

```json
{"ok": true, "action": "powerstage.calculate", "result": {}, "files": [{"path": "exports/report.html", "mime": "text/html", "size": 123}], "stdout": "", "warnings": [], "elapsed_s": 0.1}
```

Failures retain `ok:false` and `error:{type,message}`. CLI failures also retain their exit code and original output. `ok` means the call completed, not that a design is feasible, a stability target was reached, or hardware was qualified; those statuses remain inside the original results.

`catalog.modules[].examples[].request` is an editable, executable request. All example IDs are global. `result.plots` uses `{title,x,x_unit?,x_scale?,traces:[{name,y,unit?}]}`. Raw kernel results remain available as `analysis` or other named fields. Nonfinite output numbers become `null` with an explicit warning; missing quantities remain `null`, never zero.

User data lives in `/mobilefs`, configurable by `MOBILE_FS_ROOT` only for host testing. `files.write` accepts UTF-8 text or base64, `files.read` supports both encodings, and `files.list` returns recursive relative paths. Imported PSD projects go through the original strict project reader and are recomputed. Reports use the desktop report code. Persistence and OS sharing belong to the JavaScript/native host; this module alone does not make MEMFS persistent.

The advanced `cli` action accepts an argument array and one of the catalogued toolkit commands. It uses Click's in-process runner; user paths including legacy string `--csv`/`--save-plot` options are confined to the mobile filesystem. Native subprocesses are blocked; gcc/ngspice discovery reports unavailable. C99 text is not compiled verification. The standalone PSD CLI is available only with `PROJECT --report OUTPUT.html`.

`mobile_toolbox.py` and `mobile_engineering.py` add actions for the calculators, FRA, magnetics/data, three-phase PFC/PLL, DAB control/optimization, quasi-PR, existing LLC/TTPL/Vienna sessions and digital runtime. The runtime's first-order plant demonstration is explicitly a scheduler surrogate, not SPICE.

Run host regressions from the repository root:

```sh
PYTHONPATH=mobile/python:. python -m pytest mobile/python/tests mobile/tests/test_toolbox.py
```

`tests/cpython_examples.json` records actual host example runs and their corrections. These records do not establish WebAssembly, Android, iOS, instrument, or hardware qualification. Native ngspice, host compiler execution, Qt desktop windows, online catalog lookup and pdfplumber/pypdfium2 rendering are explicitly outside this runtime. PDF report generation through fpdf2 is separate; Unicode metadata requires a bundled suitable font.

`mobile_library.py` uses the original per-user MOSFET/core overlay formats under `user-libraries/`, with separate source records. It supports create/read/update/delete/import/export and actual selected-record evaluation. LLC selections propagate to the ordinary LLC analysis via its existing environment override. PFC MOSFETs are explicitly evaluated by the TTPL loss kernel; the legacy PFC CLI still uses its original built-in MOSFET database. User-core analysis requires an exact material fit rather than the original generic fallback.

Numeric type metadata from `mobile_transport.py` preserves integer-valued Python floats across JavaScript JSON parsing, so historical project identities remain unchanged. Import raw desktop project text with `project.prepare` and keep the returned request metadata while editing. The metadata restores number type only; it does not restore an old value or bypass stale-result checks.
