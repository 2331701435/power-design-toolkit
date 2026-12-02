# Topology expansion: model review and software evidence

This change completes the three previously selected additions: independent
T22 synchronous Buck, T23 four-switch non-inverting Buck-Boost, and T24
active-clamp flyback. It preserves T01 diode Buck and its legacy identity.
It does not mean every possible power-converter topology or control policy
has been implemented.

## Model review

- T22 uses positive-current CCM, complementary ideal gates, correct signed
  low-side current and full-period RMS. The independent 12 V to 5 V / 3 A,
  100 kHz / 47 uH calculation gives D=5/12, ripple=0.620567375887 A,
  Q1/Q2 RMS=1.939941149129/2.295369322553 A. Synthetic 25/12 mOhm
  conduction sums to 0.157308935475 W.
- T23 implements the physical four-device bridge. Buck holds the output
  high-side on; boost holds the input high-side on; explicit two-state
  buck-boost switches Q1/Q4 together against Q2/Q3. Auto chooses buck or
  boost, and uses the declared two-state policy at exact unity. This is
  not a continuous transition law for a specific controller. An independent
  reviewer checked 200 random operating points; maximum power residual was
  4.55e-13 W.
- T24 resolves main-on leakage commutation, main-on magnetization and
  clamp-on resonant transfer. It solves actual primary and magnetizing
  currents separately, and retains finite clamp charge and circulating
  current. Independent KCL/KVL, diode complementarity, periodicity and
  instantaneous stored-energy balance checks passed in 90 of 100 sampled
  points; the other 10 were outside the declared domain and explicitly
  rejected. Maximum energy residual was 1.71e-13 W. This is a bounded
  analytical circuit model, not an implementation of the UCC28780 controller.

T24 requires the first Llk-Cclamp resonant lobe with secondary conduction
throughout the clamp-on interval. Dead time, switch-node capacitance,
other resonance lobes, secondary early turn-off, startup and burst control
are not implemented. Signed switch currents may reverse. No ZVS/ZCS or
switching-loss conclusion follows from its ideal instantaneous voltage jumps.

## Corrections found during review

T23 constant-on devices have zero VDS in the selected ideal steady state.
Using that zero alone for device selection missed the bridge supply-voltage
requirement. Screening now retains the actual waveform peak and separately
reports `required_blocking_voltage_v`, at least the corresponding Vin/Vout
rail. This is a minimum topology requirement, not a transient-voltage rating.

Every switch has an independent public or explicitly synthetic source record.
RDS(T) needs its actual reference temperature, VGS and a documented coefficient
when temperatures differ. Q1/Q4 hard-switching energy estimates use actual
modulation-specific event voltage/current and matching T/VGS/RG. Their local
linear V/I scaling is a declared approximation, bounded by the existing
0.5..2 software screening limits; it is not a manufacturer accuracy guarantee.
Reverse commutation and T24 resonant transitions remain unknown. No Coss/Qrr
term is added to imported Eon/Eoff. A known-term subtotal is never full loss,
efficiency, junction temperature or SOA qualification.

## User paths and compatibility

The same CLI entry supports recalculated HTML reports without Qt, or a desktop
window when `--report` is omitted. GUI device edits invalidate stale results.
Saving/reopening preserves source records and recalculates losses. T23/T24
records use `switch_devices`; T22 retains `synchronous_buck_devices`; old
projects need neither. Unused new topology options are omitted on legacy save.
The old T01 example retains design identity `3999e680cbe7f7dc5c19` and its
analog loop. New topology loop synthesis and component suggestions remain
explicitly unavailable.

The editor now uses multiline source/assumption fields, scrollable parameter
and result areas, and a horizontally scrollable loss table. Per-topology scope
text explains applicable inputs; T24 labels its main inductance as Lm.

## Reproduce software checks

Install core/GUI/test requirements only in a dedicated virtual environment.
Run the new model, loss, project and desktop test modules under
`power_stage_design/tests/`. For actual Windows GUI evidence set
`QT_QPA_PLATFORM=windows` and `PYTHONUTF8=1`; a forced offscreen entry test
is not Windows-native evidence.

Local evidence includes a real `power_stage_design.__main__.main()` flow:
T23 boost -> edit Q4 -> recompute -> save/reopen -> T24 asynchronous restore,
clamp waveforms and report -> legacy T01 -> T22. This runs with the Windows
Qt platform and no window mocks. A first harness attempt used a nonexistent
window accessor; correcting that harness exposed no product failure and the
full repeated flow passed. Native screenshots and machine-readable receipts
are stored separately from source. These checks are software evidence only;
no oscilloscope measurement, hardware build, installer or release is claimed.

## Primary references

- [TI LM5146](https://www.ti.com/lit/ds/symlink/lm5146.pdf): different high-side
  and low-side loss/commutation roles.
- [TI LM5176](https://www.ti.com/lit/ds/symlink/lm5176.pdf): four-switch topology
  and buck/boost bridge roles; the implemented dual-PWM policy is explicit.
- [TI UCC28780](https://www.ti.com/lit/ds/symlink/ucc28780.pdf): active clamp,
  negative-current/dead-time considerations and primary resonance.
- [TI CSD17308Q3](https://www.ti.com/lit/ds/symlink/csd17308q3.pdf) and
  [TI CSD17577Q3A](https://www.ti.com/lit/ds/symlink/csd17577q3a.pdf): public
  per-device resistance/reference/rating metadata; no Eon/Eoff supplied.

## Final native validation result

On the local Windows 11 machine, Python 3.12.2 / PySide6 6.11.2 using the
Windows Qt platform: **647 passed, 1 deselected** in the combined relevant
regression set. The deselected historical test forces offscreen internally;
actual native main-entry evidence is supplied by the separate complete flow
above. The 125% and 150% narrow-window editor checks each passed all three
T22/T23/T24 cases. Source was frozen before this final regression.

A preceding offscreen run reported ten old schematic/font failures. The same
ten cases failed on the unchanged 640189b baseline with the offscreen backend,
and all ten passed on the same baseline using native Windows Qt. Font-family
resolution differed (missing/offscreen versus Tahoma/native). These are
preserved as environment-qualified evidence, not suppressed or claimed fixed.
The new result-to-editor dispatch bug and T24 source-return/label defects found
during integration were fixed and included in the passing final regression.

This is the complete relevant expansion regression, not the repository's
entire multi-workspace test suite or native installer qualification.
