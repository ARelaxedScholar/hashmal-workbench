# Hashmal Electrical & Underground Thermal Workbench

Interactive browser-based engineering workbench for underground duct-bank thermal design, cyclic burial analysis, NEC 2020/2023 feeder sizing, and installed-cost optimization:

1. **01 // Duct-Bank Thermal & Cost:** Neher-McGrath / IEC 60287 underground duct-bank slot arrangement, ampacity margin, concrete-envelope thermal modeling, and least-cost bank configuration search across Copper/Aluminum conductors, parallel sets, and PVC-40 trade sizes.
2. **02 // Cyclic Burial & Soil Bounds:** IEC 60853-2 24-hour cyclic load and HOMER/SCADA 8,760-hour CSV thermal analysis across soil thermal resistivity and diffusivity ranges.
3. **03 // Feeder & Conduit Schedule:** Multi-feeder NEC 2020/2023 compliance auditor and cost-ranked option comparison (conduit, cable tray, free air, DLO, SOOW) with one-click SKM Power*Tools CSV export (`skm-buses.csv`, `skm-cables.csv`, `skm-conduit-schedule.csv`).
4. **Live Market Pricing & Pinned Estimates:** Daily COMEX Copper/Aluminum and BLS Producer Price Index (steel conduit, PVC conduit, ready-mix concrete) feed (`market-prices.json`), distributor quote overrides, SHA-256 verified `.hashmal.json` estimate snapshots, `#pin=` share links, and live-market variance comparison.

Live app: <https://arelaxedscholar.github.io/hashmal-workbench/>

## Validation Summary (NEC Annex B Table B.310.7 Detail 1)

Measured parity against published NEC Annex B Table B.310.7 Detail 1 (600 V XHHW-2 copper, 3 conductors per duct in concrete-encased bank, 30" cover, `rho_soil = 90 C*cm/W`, `rho_conc = 85 C*cm/W`, `LF = 1.0`, `20 C` ambient). Schedule 40 PVC wall is slightly thicker than Annex B thin-wall EB-20 duct, yielding conservative ampacity within 3.0% across all 8 cases:

| Conductor & Duct | Temp Rating | Published NEC Annex B | Hashmal Computed | Delta |
| :--- | :---: | :---: | :---: | :---: |
| 1/0 AWG Cu in 2" PVC-40 | 75 C | 172 A | 169.60 A | -1.39% |
| 1/0 AWG Cu in 2" PVC-40 | 90 C | 191 A | 188.43 A | -1.35% |
| 4/0 AWG Cu in 3" PVC-40 | 75 C | 263 A | 255.96 A | -2.68% |
| 4/0 AWG Cu in 3" PVC-40 | 90 C | 291 A | 284.66 A | -2.18% |
| 500 kcmil Cu in 4" PVC-40 | 75 C | 427 A | 420.05 A | -1.63% |
| 500 kcmil Cu in 4" PVC-40 | 90 C | 473 A | 468.13 A | -1.03% |
| 1000 kcmil Cu in 5" PVC-40 | 75 C | 617 A | 600.98 A | -2.60% |
| 1000 kcmil Cu in 5" PVC-40 | 90 C | 684 A | 672.63 A | -1.66% |

The live **Validation Benchmarks** dialog inside the workbench runs these 8 NEC Annex B cases and 5 NEC 2020/2023 code audit self-checks (`310.10(G)`, `400.12`, `392.80(A)(2)(b)`, `250.122(B)`, `110.14(C)`) directly in the browser. Current benchmarks cover 600 V XHHW-2 3-conductor-per-duct PVC-40 concrete banks and IEC 60853-2 cyclic burial; MV/HV single-core metallic shield losses (`lambda_1`), dielectric losses, HDPE ducts, and CIGRE TB 880 Case 0-2 / 0-3 validation are planned next.
