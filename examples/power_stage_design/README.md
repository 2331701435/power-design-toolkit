# Reproducible Power Stage Designer inputs

The original M1 examples retain the historical 9.8.1 schema; the optional-model
examples were saved with the current source. All are accepted by 9.9.0 and always
recomputed on load. Saved result identities are provenance, not cached authority.
Open them in the Power Stage Designer workspace, or regenerate a report:

```bash
power-stage-design examples/power_stage_design/buck-loop.json --report buck-loop.html
```

- `buck.json`: 12V → 5V, 3A, 100kHz, 47µH, 100µF.
- `boost.json` and `flyback.json`: inspect their explicit input fields before use.
- `buck-loop.json`: Buck with a saved analog plant/compensator network.

They use ideal, declared model assumptions and are not hardware reference designs.
See [supported domains](../../docs/PSD_FEATURE_MATRIX.md).

Optional, explicitly parameterized examples:
- `two-switch-floating-nodes.json`: simultaneous gates with finite Coss/Ron,
  piecewise-resistive diodes and winding resistance; floating-node DCM solved.
- `qr-delayed-valley.json`: selected second valley with finite-Ron discharge;
  frequency is a ceiling, not an imposed switching period.
- `psfb-finite-coss.json`: 400→48 V / 5 A, positive CCM, explicit Lm/Llk/dead time
  and constant parasitic capacitances. This example intentionally does **not**
  achieve ZVS on both bridge legs.

The listed component constants are illustrative test inputs, not vendor data or
recommended hardware. Inspect their source fields and model assumptions. Restore
recomputes the numerical model and may take tens of seconds; reports include all
branch evidence and can be several megabytes.

## Explicit bridge component-target examples

- `half-bridge-dcm-suggestion.json`: T15 light-load joint-magnetic DCM,
  finite equal split capacitors on a stiff total bus, actual Lout/Lm/ratio targets.
- `push-pull-joint-ccm-suggestion.json`: T16 partial joint demagnetization in CCM.
- `psfb-magnetizing-suggestion.json`: ideal finite-Llk PSFB with explicit output
  and magnetizing ripple targets and an actual phase-duty target.

Each includes the applied source/target/change record and is recomputed on open.
These are model-validation examples, not component or transformer recommendations.
The finite-Coss PSFB inverse is a separate opt-in model and may take minutes; its
input options and cancellation remain explicit.

## Independent switch-topology examples

These examples use public TI MOSFET records at the documented 25 C / 4.5 V
reference point. Eon/Eoff are absent from these sources and remain unknown.
They are analytical calculation inputs, not recommended hardware designs.

| Project | Topology and policy | Operating point |
|---|---|---|
| `synchronous-buck-datasheet.json` | T22 positive-current CCM | 12 V to 5 V, 3 A |
| `four-switch-buck.json` | T23 auto selects buck | 12 V to 5 V, 3 A |
| `four-switch-boost.json` | T23 auto selects boost | 5 V to 12 V, 3 A |
| `four-switch-unity.json` | T23 explicit two-state buck-boost | 12 V to 12 V, 3 A |
| `active-clamp-flyback.json` | T24 complementary primary-resonance sub-mode | 12 V to 5 V, 3 A, Np/Ns=1 |

All five use 100 kHz and 47 uH (Lm for T24). T24 additionally requires
1 uH primary leakage and a 10 uF clamp capacitor. Its first-resonant-lobe and
continuous-secondary-transfer domain is deliberately bounded; unsupported
operating points are rejected. None of these models predicts full efficiency,
thermal qualification, startup or guaranteed ZVS/ZCS.

```powershell
python -m power_stage_design examples/power_stage_design/four-switch-boost.json
python -m power_stage_design examples/power_stage_design/active-clamp-flyback.json --report output/active-clamp-flyback.html
```

Omit `--report` for the desktop entry. Separate per-switch source records are
saved under `switch_devices` for T23/T24; T22 retains its existing field.
Old projects do not require new fields and are recalculated when opened.
