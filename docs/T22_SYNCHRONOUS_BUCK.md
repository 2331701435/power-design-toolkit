# T22: synchronous Buck, positive-current CCM

T22 is an independent topology. T01 remains the existing diode Buck, including
its CCM/BCM/DCM behavior and saved project identities. This feature adds no
four-switch Buck-Boost or active-clamp flyback model.

## Model domain and references

The first T22 model requires 0 < Vout < Vin, a strictly positive inductor valley
current, zero dead time and zero diode drop. Only `auto` and `ccm` are accepted.
Unsupported topology-specific options are rejected. The switches are ideal and
complementary; there is no dead-time interval, reverse-current mode, DCM,
shoot-through, finite transition, gate drive, thermal network or magnetic loss
model. Device loss estimates are a separate post-processing calculation and do
not change duty, waveforms or the ideal power balance.

Q1 current is drain-to-source from VIN to SW. Q2 current is drain-to-source from
SW to GND and is **negative** during freewheeling. Both displayed RMS values use
the complete switching period. Absolute current peaks are used for rating
screening; the signed waveform and extrema are retained.

The independent reference calculation is:

- D = Vout / Vin.
- Delta-I = (Vin - Vout) D / (L fsw).
- Ivalley = Iout - Delta-I/2 > 0, Ipeak = Iout + Delta-I/2.
- I-Q1-rms² = D (Iout² + Delta-I²/12).
- I-Q2-rms² = (1-D) (Iout² + Delta-I²/12).

For 12 V to 5 V, 3 A, 100 kHz, 47 µH: D=5/12, Delta-I=0.620567375887 A,
Q1 RMS=1.939941149 A, Q2 RMS=2.295369323 A. The synthetic 25/12 mΩ example
has conduction loss 0.157308935475 W (about 157.309 mW). Synthetic values are
arithmetic fixtures, not claims about a commercial device.

## Two independent device records

A T22 project has a top-level `synchronous_buck_devices` object with independent
`Q1` and `Q2` records. Either record or individual optional measurements may be
`null`; absent data stays unknown. Legacy `selected_device` is not accepted for
T22, to prevent an old single-device selection from being mistaken for both FETs.
Old projects need no new fields. Restore recomputes the stage and validates the
records; report export recomputes the loss assessment from the current records.

Each device records its part number, data kind (`datasheet` or `synthetic`),
source URL/note, operating junction temperature, gate voltage/resistance,
conditional voltage/current ratings, RDS(on), its reference temperature and
VGS, and an optional documented linear temperature coefficient. R(T) =
Rref [1 + alpha (T - Tref)] is only used when the necessary data is known.
The coefficient is an explicit approximation, not an automatically inferred
material constant. At T=Tref it is unnecessary. A changed temperature with no
coefficient, or a mismatched gate voltage, leaves conduction loss unknown.

High-side Eon and Eoff may be supplied independently, in joules, with reference
VDS, ID, temperature, VGS, RG, source, energy coverage and a scaling assumption.
The first implementation uses a documented local V/I proportional estimate,
with Q1 turn-on valley current and turn-off peak current. Temperature, gate
voltage and gate resistance must match the reference; outside the declared
software scaling limits the estimate remains unknown. Linear current scaling
is an approximation: manufacturer energy curves should replace it where needed.

Q2's reverse-channel commutation is not represented by a forward hard-switching
double-pulse Eon/Eoff pair. Its switching loss remains unknown in this first
model, even when a forward energy record is supplied. The software does not
invent a zero, assume ZVS, or sum Coss/Eoss/Qrr on top of supplied switching
energy. Their treatment depends on the original measurement's coverage.

The report distinguishes known conduction/switching contributions and their
**known-item subtotal** from `total_loss_w: null`. It makes no full converter
efficiency or thermal qualification claim. Gate drive, unresolved commutation,
magnetics, capacitor ESR and other missing contributions remain explicit.

## Public datasheet example

[`synchronous-buck-datasheet.json`](../examples/power_stage_design/synchronous-buck-datasheet.json)
uses two 30 V TI MOSFETs at 25 °C and VGS=4.5 V:

| Branch | Device | RDS(on), maximum | Reference |
|---|---|---|---|
| Q1 | CSD17308Q3 | 11.8 mΩ | p3, ID=10 A |
| Q2 | CSD17577Q3A | 6.4 mΩ | p3, ID=10 A |

Sources: [CSD17308Q3 datasheet](https://www.ti.com/lit/ds/symlink/csd17308q3.pdf)
and [CSD17577Q3A datasheet](https://www.ti.com/lit/ds/symlink/csd17577q3a.pdf).
Their typical normalized RDS(on) curves (p6, Figure 8) are plotted against case
temperature and have not been digitized into a coefficient. The example leaves
that coefficient unknown. Neither source supplies Eon/Eoff, so both switching
estimates remain unknown; Qg, Coss and tr/tf are not substituted for energy.
The conditional PCB current ratings retained in source notes are not proof of
current capability or junction temperature in this design.

[`synchronous-buck-synthetic.json`](../examples/power_stage_design/synchronous-buck-synthetic.json)
is separately labeled synthetic and exercises the known-energy calculation
and the requested 25/12 mΩ conduction arithmetic.

## Run and reopen

From the repository root, after a core editable install in a virtual environment:

```sh
python -m power_stage_design examples/power_stage_design/synchronous-buck-datasheet.json --report output/synchronous-buck.html
power-stage-design examples/power_stage_design/synchronous-buck-synthetic.json --report output/synthetic.html
```

With the GUI extras installed, open the example using the same command without
`--report`, or select **Synchronous Buck** in Power Stage Designer. Q1 and Q2
have separate editable device records and selectable waveforms. Save/reopen
preserves those records, not historical loss results. Analog-loop synthesis and
parameter suggestions for T22 are outside this first increment.

Software validation covers formulas, domain refusal, public CLI, project
round trips, current report evidence, and the available Qt rendering path.
Linux offscreen Qt evidence is not a Windows native installer test. No hardware
waveforms or oscilloscope measurements are required or claimed.

## Continue on Windows

Use a new destination directory and Python 3.10 or later. In PowerShell:

```powershell
git clone --branch feat/synchronous-buck https://github.com/2331701435/power-design-toolkit.git power-design-toolkit-sync-buck
cd power-design-toolkit-sync-buck
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[gui]"
.\.venv\Scripts\python.exe -m power_stage_design examples/power_stage_design/synchronous-buck-datasheet.json
```

Append `--report output/synchronous-buck.html` for the headless path. These are
source-run instructions; this feature branch has not been qualified as a native
Windows installer or a release.

## Loss-method sources

- [Infineon switching-energy estimation](https://community.infineon.com/t5/Knowledge-Base-Articles/Estimating-SiC-MOSFET-switching-losses-in-applications/ta-p/709113): reference-condition correction; current/RG dependencies should come from the relevant curves.
- [TI LM5146 datasheet](https://www.ti.com/lit/ds/symlink/lm5146.pdf), pp30–31: synchronous low-side channel/body-diode commutation has different loss terms from high-side hard switching.
- [Infineon CoolGaN loss-modeling guide](https://www.infineon.com/assets/row/public/documents/24/42/infineon-design-guide-gallium-nitride-coolgan-totem-pole-pfc-power-loss-modeling-applicationnotes-en.pdf), p12 before Eq30: this source's measured Eon/off already includes Eoss.
- [Infineon AN2025-10](https://www.infineon.com/assets/row/public/documents/24/42/infineon-an2025-10-understanding-and-interpreting-the-coolsic-mosfet-1200v-datasheet-applicationnotes-en.pdf), pp23,26: energy coverage and opposite-switch reverse-recovery effects are source-specific.
