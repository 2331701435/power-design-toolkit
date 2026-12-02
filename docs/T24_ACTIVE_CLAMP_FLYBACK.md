# T24: primary-resonance active-clamp flyback

T24 is a new independent topology. It does not rename T09 flyback, T10
2-switch flyback, T11 QR flyback, or T12 active-clamp **forward**. Existing
models and project identities are preserved.

This increment implements an exact ideal **complementary primary-resonance
sub-mode**. It resolves finite primary leakage inductance, a finite clamp
capacitor, nonzero clamp-switch current, and the overlap while secondary current
commutates at main-switch turn-on. It does not implement every active-clamp
operating mode or a commercial controller's control law.

## Circuit and sign conventions

- Input source: VIN to GND.
- Series leakage inductance Llk: VIN to P.
- Ideal transformer primary: P (dot) to SW, with parallel primary-referred Lm.
- Main MOSFET Q1: drain SW, source GND.
- Clamp MOSFET Q2: drain CC, source SW.
- Clamp capacitor Cclamp: positive plate CC, negative plate VIN.
- Secondary winding: ISO (dot) to S; D1 anode S and cathode OUT.
- Output capacitor and load: OUT to ISO.

`inductance_h` is **Lm**, `leakage_inductance_h` is primary-referred Llk, and
`turns_ratio_np_ns` is Np/Ns = n. The new optional input is:

```json
"active_clamp_options": {"clamp_capacitance_f": 0.00001}
```

Omitting the option selects the documented 10 uF reference default, not a
component recommendation. A finite positive Llk must be supplied explicitly.
The common `magnetizing_inductance_h` field is rejected here to avoid silently
using two different values for Lm.

The actual winding/leakage current is ip (VIN toward SW). The magnetizing state
is im. Secondary rectifier current is n(im - ip). During Q2-on, capacitor
current into CC is ip and Q2 drain-to-source current is **-ip**. Q1 current
is ip during Q1-on. Both MOSFET current waveforms include negative current;
RMS values use the complete period, including off intervals.

## Supported domain

Vin, Vout, Iout, frequency, Lm, Llk, Cclamp and Cout must be finite and positive.
Dead time and diode drop must be zero. Main and clamp gates are complementary.
The model uses a stiff output voltage for state slopes and reconstructs Cout
ripple afterward; it warns when ripple exceeds the inherited 10% criterion.

The solution requires:

1. A nonzero clamp-on interval after leakage commutation.
2. The first Llk-Cclamp resonant lobe, 0 < theta < pi.
3. Enough clamp voltage to keep D1 conducting throughout Q2-on.

The implementation explicitly rejects small clamp capacitance/early secondary
turn-off, additional resonant lobes, unsupported parasitic options, DCM/BCM
control requests, finite dead time and finite diode drop. It does not clip
secondary current to make an invalid trajectory appear feasible.

Magnetizing current may cross zero in a valid trajectory: `mode=auto` returns
`ACF` in that case. `mode=ccm` requires positive magnetizing current throughout.
A positive magnetizing current does **not** imply positive Q1 or Q2 current.
Burst, startup, transient control, variable-frequency valley control and
secondary-resonance ACF are outside this increment.

## Equations and closure

Let T=1/fsw, Vr=n Vout, a=Vr/Lm, b=(Vin+Vr)/Llk, c=Vin/(Lm+Llk), and A=a+b.
Define the magnetizing ramp fraction d0=a/(a+c). There are three intervals:

| Interval | Duration | State equations | Rectifier |
|---|---:|---|---|
| Q1 on, leakage commutation | tc | dip/dt=b; dim/dt=-a; dvc/dt=0 | on, current n(im-ip) |
| Q1 on, magnetizing ramp | d0 T | dip/dt=dim/dt=c; dvc/dt=0 | off |
| Q2 on, resonant transfer | tr | dip/dt=(Vr-vc)/Llk; dim/dt=-a; dvc/dt=ip/Cclamp | on |

Output charge fixes `tc=2 Iout/[n A (1-d0)]`. Then `tr=(1-d0)T-tc`,
Q1 duty `D=d0+tc/T`, and peak current `p=(A tc+a tr)/2`.

At the start of Q1-on, ip=-p and im=p-a tr. After commutation ip=im;
after the ramp both equal p. During Q2-on, with local time t:

- theta=tr/sqrt(Llk Cclamp), Z=sqrt(Llk/Cclamp), U=Z p cot(theta/2).
- ip(t)=p cos(wt)-(U/Z) sin(wt), where w=1/sqrt(Llk Cclamp).
- im(t)=p-a t.
- vc(t)=Vr+U cos(wt)+Z p sin(wt).

Cclamp starts and ends at Vr+U. Its net charge is zero, and ip ends at -p.
For 0<theta<pi, vc reaches its minimum Vr+U at the two ends. The domain check
`U > Llk a` therefore keeps the secondary current nonnegative and increasing
throughout the resonant interval; it subsequently falls to zero during tc.
The charge delivered to the output is `n A tc(tr+tc)/2 = Iout T`.

The source current is ip during Q1-on and **zero during Q2-on**: clamp-return
current cancels winding current at VIN. Its integral gives Pin=Vout Iout.
Lm and Llk volt-seconds, Cclamp charge, output-capacitor charge, and all three
state periodicity residuals are reported. The polynomial/harmonic waveforms
used for plots are the same functions integrated for device stresses; no
triangle is substituted for resonant clamp current.

## Reproducible reference case

The following is a public, nonproprietary engineering example, not a hardware
measurement or a vendor reference design: 12 V to 5 V, 3 A, 100 kHz,
Lm=47 uH, Llk=1 uH, n=1, Cclamp=10 uF, Cout=100 uF.

| Quantity | Analytic result |
|---|---:|
| Q1 duty | 0.348507462687 |
| Leakage commutation overlap | 0.500000 us |
| Q1 current valley / peak | -4.623134328 / +4.623134328 A |
| Q1 period RMS | 2.390323791 A |
| Q2 period RMS | 2.326802944 A |
| Q1 blocking-voltage peak | 18.705210841 V |
| Q2 blocking-voltage peak | 17.877728267 V |
| Cclamp mean / peak voltage | 6.230521717 / 6.705210841 V |
| Ideal input/output power | 15 W / 15 W |

Cclamp is deliberately large enough for this stated sub-mode. Replacing it
with a much smaller value without changing frequency/load can leave the model's
domain; the calculator then rejects the case rather than returning flyback
numbers with a fictitious clamp current.

## Datasheet loss interpretation

Independent Q1/Q2 records can estimate conduction as period Irms squared times
referenced RDS(on) at the stated temperature. The actual winding current includes
leakage and clamp circulation, so magnetizing RMS alone is insufficient.

Q1/Q2 switching energies are **unknown** in this ideal model. No finite Coss,
dead-time transition or gate-driver model establishes ZVS/ZCS, and a conventional
hard-switching Eon/Eoff pair is not applied blindly to signed clamp commutation.
The instantaneous ideal voltage changes do not establish zero real transition
loss or a finite transition-current peak. Coss/Eoss/Qrr, gate drive, copper,
core, capacitor ESR, PCB parasitics and thermal feedback are not added implicitly.
A known conduction subtotal is neither total loss nor converter efficiency.

## Software evidence and references

`power_stage_design/tests/test_active_clamp_flyback.py` independently integrates
KVL/KCL ODEs with SciPy, including output charge and source energy; compares
states and full-period RMS integrals with the harmonic solution; exercises a
negative magnetizing valley; and checks explicit refusal outside the sub-mode.
Those are software checks. They are not measurements and do not claim a stable
closed-loop controller or a qualified transformer/MOSFET design.

The circuit concept and cautions are grounded in primary manufacturer sources;
the equations above are independently derived for this explicitly simplified
circuit:

- [TI UCC28780 datasheet, Rev A](https://www.ti.com/lit/ds/symlink/ucc28780.pdf),
  sections 7.4.1-7.4.2 (pp21-22), explains negative magnetizing current and
  transition timing used for ZVS. Section 8.2.2.3 (p41) distinguishes primary
  Llk-Cclamp resonance from secondary resonance and discusses the clamp-capacitor
  tradeoff between conduction current and clamp-switch turn-off loss. The
  model here does not simulate that controller or infer its ZVS performance.
- [TI UCC2897A datasheet, Rev G](https://www.ti.com/lit/ds/symlink/ucc2897a.pdf),
  overview and feature list, documents fixed-frequency complementary active-clamp
  drive with programmable delays. This model explicitly omits those finite
  delays and the controller's regulation/protection behavior.
