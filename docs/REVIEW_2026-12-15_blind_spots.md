# Independent review of the laser TCT analyses (2026-12-15)

Reviewer: independent agent (Opus, medium effort), read-only. It read the code (laserdaq/, notebooks A0-A7, docs), the real results so far, and the text of the TCT reference PDFs (tct/docs/reference_pdfs: AC-LGAD testbeam/laser papers, ePIC TOF talks, Keysight 7000B programmer's guide).
"(inf.)" = the reviewer's inference, not stated in a reference. **Check** = my check of the claim against the code.

## A. Critical (could make quoted numbers wrong)
1. **Pulse under-sampled.** At 0.5 ns the strip pulse covers 2-3 samples (our own T2 log). CFD50 uses the largest sample and a straight line between two samples, so the CFD time depends on the sampling phase (inf.).
   - References: Matsutani uses the same algorithm with 100 ps samples (0904_matsutani l.198-207).
   - "Studying AC-LGAD strip sensors from laser and testbeam" fits the rising edge with a 2nd-order polynomial (l.197), shows a sampling-rate dependence (Fig. 5), and ran the same MSO7104B at 4 GSa/s (l.130).
   - **Check:** confirmed in T2 and features.py.
2. **Ch1-vs-trigger spread (170 ps) is not the sync's jitter.** The preamble (XORigin) is read once per point and must not change, so the time axis carries no sub-sample trigger position.
   - A flat 0.5 ns window gives about 144 ps (inf.).
   - **Consequence:** `TIME_REF="trigger"` (A7) and the "strip alone" widths (A5 1c) are not valid timing numbers.
   - **Check:** confirmed: scope.py reads the preamble once per point.
3. **The three-way split is ill-conditioned here.** σ1² is a small difference of large numbers, and the sampling errors are correlated between channels.
   - Do not quote "Ch1 = 39 ps".
   - A model-free bound is σ(Ch1) ≲ 60 ps, from the best per-point Ch3−Ch1 width.
4. **The A5 "walk" fit is mostly position.** It is pooled over x with one global median, but the arrival time grows with distance from the strip, about 1 ps/µm and up to ~450 ps at the neighbour (1015_matsutani_TOFG l.276). The 131 → 108 ps improvement is therefore mostly a delay correction (inf.).
5. **The A4 "expected from noise" check is not independent.** It propagates the measured spread of f.
   - An independent prediction uses the baseline noise: σx = P·N·(dh/df)·√(a1²+a2²)/(a1+a2)² (Eq. 2 of "Studying…").
   - **Check:** A4 uses `sigma_f` from the waveforms, so it is a consistency check, not a noise prediction.

## B. Important missing checks and corrections
- **Bimodal lead−sub histogram.** Explained by a per-channel offset combined with the transverse delay. The references calibrate per-channel delays first ("Measurements…" l.731; 0904).
- **Ch4 worse than ch3.** The unread strips are floating (xy_lab.toml), so ch2 and ch4 have a floating neighbour. In "Studying…" all strips are bonded to readout. Test: swap the cables, or terminate the unread strips in 50 Ω.
- **Per-point median subtraction uses the true stage position.** In real use the delay correction comes from the reconstructed position, which adds about σ_pos/v_eff ≈ 33 ps at 30 µm (07016_syano l.347). A5/A7 widths are therefore optimistic. References apply delay maps ("First survey" §6.1).
- **Delay along the strip** (~115 ps over 9.4 mm, 1015 l.292) matters when offsets are pooled over rows or strips.
- **Time drift** (up to 118 ps, A2) is not corrected in quantities pooled over the run: A7 offsets, walk fit, raw widths.
- **No MIP equivalence.**
  - The references tune the laser to the beam amplitude ("Studying…" l.431; 20260716 l.90).
  - We read 50 Ω directly with no amplifier, at about 14 mV mid-gap. That is roughly 20-30 MIP-equivalent (inf., order of magnitude). Gain suppression is possible with a 3.2 µm spot.
- **S/N about 5-10 vs about 90 in the references.** The references rescale laser results by N_beam/N_laser. Without that, our 30 µm and ~100 ps cannot be compared with the 9-10 µm and 23-27 ps in the literature.

## C. Minor
- t_x is weighted by amplitude; the references use a² ("First survey" Eq. 6.4) or 1/σ².
- Noise is the std over time within a waveform. Repeating pickup (for example from the sync edge) inflates it. The spread over events at a fixed sample is cleaner.
- The errors σ/√(2(N−1)) ignore truncation and centring. No systematic uncertainties are quoted (CFD fraction, windows, amp vs amp_fit, polynomial degree, row split).
- The A4 median over x hides the x dependence. The references give results versus x, split into one-strip and two-strip events with efficiencies.
- Temperature is not logged. The wavelength (1054 vs 1064 nm) is not confirmed.
- **Not a problem:** the 8-bit step (0.63 mV) is far below the noise (2.15 mV).

## E. Next steps, ranked (value / effort), each with a test
1. **Run A5 1c on xy_lab.** Expect a flat Ch1 phase, t(Ch1) as a ~0.5 ns box, and Ch3−Ch1 versus phase not flat. That would confirm A1 and A2.
2. **Better timing extraction.** Use a fixed threshold or edge fit on Ch1, and an edge fit or sinc interpolation with level = amp_fit on the strips. Expect the per-point Ch3−Ch1 width at 22 mV to fall below 60 ps and the phase dependence to flatten.
3. **Fit the channel offset and transverse delay from t3−t4 versus x.** Expect a straight line. After correction, lead−sub becomes unimodal.
4. **Redo the walk fit per point or in position bins.** Expect the slope to fall to near zero if it is really the delay.
5. **Swap the ch3 and ch4 cables, and terminate the unread strips in 50 Ω.** See whether the bad timing follows the strip, follows the cable, or disappears.
6. **Query `:WAVeform:XORigin?` after each of 100 `:DIGitize`.** Expect it to be constant, which means no sub-sample trigger information.
7. **Intensity scan at mid-gap.** Expect amplitude and charge linear in intensity, with f and t unchanged (saturation check). Then fix the MIP-equivalent intensity.
8. **Two-strip-only run at 4 GSa/s (2 channels).** Compare t3−t4 at mid-gap with the 2 GSa/s result.
9. **Implement Eq. 2 of "Studying…" and report σx(x).**
10. **Log temperature, and correct the time drift using the reference points.**
