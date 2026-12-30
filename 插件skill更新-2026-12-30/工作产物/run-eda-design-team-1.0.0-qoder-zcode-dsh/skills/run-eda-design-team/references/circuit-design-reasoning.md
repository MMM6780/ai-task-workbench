# Circuit Design Reasoning

## Fixed Loop

`意图 → 拓扑 → 计算 → 最坏情况 → 仿真 → 实现 → 实测 → 记录`

Worst-case analysis must include 回流路径, tolerance, temperature, supply variation, and load transients.

## Required Questions

1. What is the signal, reference, and return path?
2. What are voltage, current, power, frequency, tolerance, and temperature limits?
3. Where can noise enter, and through which coupling path?
4. Is feedback polarity correct, and is stability margin adequate?
5. Are supply and ground returns continuous?
6. Can switching, insertion, removal, or power-up create transients?
7. Does the change affect tone, function, or interfaces?
8. What is the smallest reversible change?

## Before Freezing a Topology

- Check every device's datasheet hard limits against the real supply before committing (case: LM13700 requires 10–36 V total supply, so direct 9 V operation is invalid; solution used an internal boost + LDO rail and recorded noise/startup risks).
- Check control-law sign, range, and output-stage operating point at the actual single-supply rails. An early law saturated negative and produced a wrong DC window; a shared-NET error also tied op-amp inputs and output together. Verify DC operating points explicitly.
- Run independent review of the first topology. It may be rejected; record superseded designs and decision dates rather than hiding them.
- Verify control/current-sink conflicts and output-stage headroom; the simplest topology may not meet the audible requirement.

## Calculation Record

Every key decision records intent, formula, units, inputs, worst-case assumptions, result, margin, failure mode, and verification method.

## Audio Additions

Check supply tree, local decoupling, bias, input/output impedance, gain, clipping, tone filters, dry/wet blend, envelope/control, true bypass, pop suppression, high-impedance protection, noise, and device variance.

## Honesty Rule

Simulation checks direction and magnitude under stated assumptions. It does not replace measurement, manufacturer models, tolerance analysis, or same-level listening tests. When vendor/models are unavailable, open simulation, model, startup, noise, and hardware risk IDs with closure conditions instead of claiming sign-off.
