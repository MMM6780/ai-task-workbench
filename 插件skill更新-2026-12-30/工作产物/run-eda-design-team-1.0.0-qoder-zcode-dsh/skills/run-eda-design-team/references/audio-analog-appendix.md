# Audio Analog Appendix

Use this appendix for low-voltage audio effecters, preamps, pedals, and analog signal chains.

## Supply

- Define the supply tree and local return paths.
- Check device datasheet hard limits before choosing direct vs boosted rails. Example: LM13700 requires 10–36 V total supply and cannot run from a direct 9 V rail.
- Record extra switching noise, startup, and protection risks when adding a boost/LDO rail.
- Check bulk, entrance, and local high-frequency decoupling separately.
- Estimate current, voltage drop, temperature rise, and transient margin.

## Signal Chain

- Record input/output impedance and nominal levels.
- Verify bias and operating point under tolerance and temperature; simulate DC operating points at the actual rails to catch saturated control laws and tied/shared nets.
- Check gain, clipping, tone filters, dry/wet blend, and control/envelope paths.
- If the first topology cannot meet the audible requirement (e.g. light vs heavy playing), redesign with independent review and record the decision.
- Preserve true bypass and switching pop behavior.

## Noise and Stability

- Identify high-impedance nodes and leakage paths.
- Review feedback polarity, phase margin, oscillation, and recovery.
- Check supply rejection, switch transients, and radiated or coupled noise.
- Audit PCB return-path continuity and pour fragmentation; silent-by-design grounding can be defeated by fragmented copper.

## Component Selection

- Do not substitute parts that audibly affect the intended tone without approval.
- Record manufacturer model, tolerance, voltage, temperature, and footprint.
- Treat generic simulation models as approximations; record when vendor models are absent.
- Use Supplier Part/LCSC numbers consistently and derive BOM from the native source; audit duplicates, coverage, and PCB MPN parity.

## Verification

- Measure DC operating points, supply ripple, noise, drift, transient response, and clipping.
- Compare listening at matched volume with the same phrase, guitar, amplifier, and recording path.
- Never claim superiority from topology or simulation alone.
- Behavioral simulation is direction-and-magnitude evidence only; list unclosed model/tolerance/hardware risks.
