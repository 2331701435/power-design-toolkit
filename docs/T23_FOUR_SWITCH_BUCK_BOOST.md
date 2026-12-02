# T23: four-switch non-inverting Buck-Boost

T23 is independent of T05 (the existing two-switch Buck-Boost). It has four
separately modeled MOSFET branches, including the channels held on in buck or
boost operation. T01, T05 and T22 keep their existing equations and project
identities. This is an ideal steady-state screening model, not a controller
simulation or an experimentally verified converter.

## Circuit and signed references

- Q1: drain VIN, source A; Q2: drain A, source GND.
- L1: current from A to B, voltage A minus B.
- Q3: drain OUT, source B; Q4: drain B, source GND.
- Cin: VIN to GND; Cout: OUT to GND. Output voltage is positive.

In positive-current operation, Q2 and Q3 carry negative drain-to-source current.
Their negative waveform is intentional. RMS, absolute peak stress and loss
screening use the full period, including zero-current intervals.

## Declared modulation

Set `inputs.four_switch_options.modulation` to `auto`, `buck`, `boost`, or
`buck_boost`. Omitting the options uses `auto`.

| Policy | Rising-current interval D | Falling-current interval 1-D | D | Mean IL |
|---|---|---|---|---|
| buck, Vin > Vo | Q1/Q3 on | Q2/Q3 on | Vo/Vin | Io |
| boost, Vin < Vo | Q1/Q4 on | Q1/Q3 on | 1 - Vin/Vo | Io Vo/Vin |
| buck_boost | Q1/Q4 on | Q2/Q3 on | Vo/(Vin + Vo) | Io/(1-D) |

Q3 is continuously on and Q4 off in buck. Q1 is continuously on and Q2 off in
boost. `result.duty` describes the rising-current interval; the separate
`q1_duty` through `q4_duty` metrics remove ambiguity about individual gates.

`auto` selects buck when Vin > Vo and boost when Vin < Vo. **At exact equality it
selects the declared two-state buck_boost policy and emits a warning.** This is a
discrete choice, not a continuous transition algorithm. Inductor current and
losses may jump when crossing that exact point. Use explicit `buck_boost` when
comparing a consistent modulation over a sweep. Minimum pulse widths,
bootstrap refresh, pulse skipping, hysteresis and proprietary controller
transition regions are not modeled.

The primary topology/operating-mode reference is the public
[TI LM5176 Rev D datasheet](https://www.ti.com/lit/ds/symlink/lm5176.pdf),
sections 7.1, 7.3.1, and 8.2.2.12-13. TI distinguishes buck and boost switch roles
and uses its own transition scheme around unity. **This implementation does not
claim to reproduce that transition scheme.** The explicit two-state policy and
formulas below are independently derived from the displayed circuit.

## Equations and checks

Let T = 1/fsw, L = L1, and let Vup/Vdown be the two inductor voltages:

- buck: Vup = Vin - Vo, Vdown = -Vo;
- boost: Vup = Vin, Vdown = Vin - Vo;
- buck_boost: Vup = Vin, Vdown = -Vo.

Volt-second balance gives `D Vup + (1-D) Vdown = 0`.
`DeltaI = Vup D/(L fsw)` and `Ivalley/Ipeak = ILmean -/+ DeltaI/2`.
The squared full-period RMS of a channel conducting for a fraction g is
`g (ILmean^2 + DeltaI^2/12)`. A continuously conducting channel has g=1.
All four current waveforms and all four blocking-voltage waveforms are retained.

The output current is `-iQ3`, the source current is `iQ1`, and the reconstructed
output-capacitor current is `-iQ3 - Io`. KCL at A is `iQ1 - iQ2 - iL = 0`;
at B it is `iL + iQ3 - iQ4 = 0`. Tests verify these equations at interior points,
independently integrate each gate interval, and check capacitor charge, inductor
volt seconds, and input/output power. For equal synthetic channel resistances,
exactly two channels conduct at every instant, giving total conduction
`2 R (ILmean^2 + DeltaI^2/12)`; this is a numerical fixture, not datasheet data.

For the public numerical inputs 12 V to 5 V, 3 A, 100 kHz and 47 uH, buck mode
gives D=5/12 and DeltaI=0.620567375887 A. Q1/Q2 RMS are
1.939941149/2.295369323 A; Q3 continuously carries the full IL RMS and Q4 current
is zero. At 12 V to 12 V with the same load/frequency/inductance, two-state
buck_boost gives D=0.5, ILmean=6 A, and DeltaI=1.276595744681 A.

## Loss and model limits

Q1 is the forward hard-switching branch in buck; Q4 in boost; both in two-state
buck_boost. Their event currents are explicitly the valley at turn-on and peak
at turn-off, with Vin blocking Q1 and Vo blocking Q4. The
`four_switch_commutation()` interface exposes those event values and frequencies
for the independent datasheet screening layer. Q2/Q3 reverse-channel commutation
cannot be replaced with a forward hard-switching energy pair. A channel held
on/off has no periodic gate event under this ideal policy; that does not exclude
parasitic loss in a physical converter. Missing device data remains unknown.

The stage requires strictly positive-current CCM, zero dead time and zero diode
drop. Boundary conduction, DCM, reverse current, nonideal voltage drops,
transformer/leakage options and finite switching transitions are refused rather
than ignored. No ZVS or reverse-recovery conclusion is inferred. ESR, gate-drive,
magnetic and thermal losses remain outside this ideal stage. Device losses are
post-processing and are not fed back into duty or the ideal power balance.

A stiff output voltage determines current slopes; Cout voltage ripple is
reconstructed from the same charge-balanced current. The shared model warns
when ripple exceeds ten percent and refuses a reconstructed voltage crossing
zero. Large ripple therefore needs a dynamic switching model.

## Software checks

Run from the repository's isolated virtual environment:

```text
python -m pytest power_stage_design/tests/test_four_switch_buck_boost.py -q
```

The checks include buck, boost, dual PWM at step-up/step-down/unity, all four
channel stresses and signed terminal references, event metadata, unsupported
input refusal, legacy T01 identity and T05/T22 regression. GUI, project and report
integration are separately tested through their public entry points.
