# Out-of-sample test of the warranty-budget policies (paper only)

Policy: locked cost-aware LP on causal 90-day hour-of-day climatology P50, settled at realised DA. Cash: market cash net of sourced fee (0.015 €/MWh) and slippage (0); wear not deducted. Battery 1 MW / 2 MWh, physics addend 1.63 €/MWh per side. ASSUMED warranty 365 EFC/yr, ≤ 2 EFC/day. Selection: max mean 15-y NPV (base fade) s.t. calibration year-1 EFC <= 365.5; pools 'all' and 'budget_only' (flat/bank/shadow).

## Per window (each scored in-sample)

| Policy | W1 cash y1 (€) | W1 EFC | W1 NPV (€) | W2 cash y1 (€) | W2 EFC | W2 NPV (€) | W3 cash y1 (€) | W3 EFC | W3 NPV (€) |
|---|---|---|---|---|---|---|---|---|---|
| `proxy_addend10` | 46,425 | 408 | 392,795 | 60,967 | 450 | 509,961 | 66,015 | 346 | 559,153 |
| `physics_uncapped` | 55,611 | 638 | 458,392 | 70,333 | 656 | 576,168 | 73,051 | 561 | 605,679 |
| `physics_flat_cap` | 43,647 | 364 | 369,397 | 55,044 | 364 | 463,578 | 65,641 | 356 | 554,890 |
| `physics_bank_cap` | 43,727 | 365 | 370,027 | 55,044 | 364 | 463,578 | 66,198 | 364 | 559,215 |
| `physics_shadow_2.5` | 43,627 | 365 | 369,126 | 55,044 | 364 | 463,578 | 67,090 | 364 | 566,789 |
| `physics_shadow_5` | 43,852 | 365 | 371,066 | 55,288 | 364 | 465,099 | 67,261 | 364 | 568,009 |
| `physics_shadow_10` | 43,662 | 364 | 369,137 | 55,051 | 352 | 463,826 | 65,773 | 351 | 556,130 |
| `physics_shadow_20` | 42,930 | 350 | 364,219 | 54,123 | 343 | 456,795 | 65,589 | 344 | 554,965 |
| `const_addend_tuned_insample` | 44,031 | 365 | 373,899 | 55,596 | 365 | 469,960 | 66,717 | 364 | 563,780 |

Tuned constant addend (bisected to 365 EFC in each window): W1 10.93, W2 14.79, W3 8.79 €/MWh.
W3 bank row reproduces the v0.8.0 published 559,215 €: **True**.

## Walk-forward

Pool `all` includes the constant addend bisected to 365 EFC on the calibration window(s); pool `budget_only` allows only policies whose warranty compliance is structural (flat / bank / shadow budgets).

| Calibration → test | Pool | Chosen | Chosen NPV on test (€) | Chosen EFC on test | Meets warranty on test | Bank NPV (€) | Proxy NPV (€) (EFC) | Best feasible on test | Regret vs best feasible (€) |
|---|---|---|---|---|---|---|---|---|---|
| W1 → W2 | all | `const_addend_tuned` | 504,734 | 435 | **no** | 463,578 | 509,961 (450) | `physics_shadow_5` | n/a (breaks warranty) |
| W1 → W2 | budget_only | `physics_shadow_5` | 465,099 | 364 | yes | 463,578 | 509,961 (450) | `physics_shadow_5` | 0 |
| W2 → W3 | all | `const_addend_tuned` | 516,045 | 280 | yes | 559,215 | 559,153 (346) | `physics_shadow_5` | 51,964 |
| W2 → W3 | budget_only | `physics_shadow_5` | 568,009 | 364 | yes | 559,215 | 559,153 (346) | `physics_shadow_5` | 0 |
| W1+W2 → W3 | all | `const_addend_tuned` | 545,234 | 325 | yes | 559,215 | 559,153 (346) | `physics_shadow_5` | 22,775 |
| W1+W2 → W3 | budget_only | `physics_shadow_5` | 568,009 | 364 | yes | 559,215 | 559,153 (346) | `physics_shadow_5` | 0 |

Carried tuned addend: W1 → W2: 10.93 €/MWh (test-window in-sample value 14.79); W2 → W3: 14.79 €/MWh (test-window in-sample value 8.79); W1+W2 → W3: 12.86 €/MWh (test-window in-sample value 8.79).

Daily cash on the test window (7-day block bootstrap, 400 draws, 90 % CI):
- W1 → W2 [all]: `const_addend_tuned` − `proxy_addend10`: -1.88 €/day [-3.67, -0.25]
- W1 → W2 [all]: `const_addend_tuned` − `physics_bank_cap`: +14.40 €/day [6.56, 25.00]
- W1 → W2 [budget_only]: `physics_shadow_5` − `proxy_addend10`: -15.60 €/day [-25.12, -7.28]
- W1 → W2 [budget_only]: `physics_shadow_5` − `physics_bank_cap`: +0.67 €/day [-0.71, 2.08]
- W2 → W3 [all]: `const_addend_tuned` − `proxy_addend10`: -15.51 €/day [-21.74, -9.82]
- W2 → W3 [all]: `const_addend_tuned` − `physics_bank_cap`: -16.01 €/day [-23.03, -10.05]
- W2 → W3 [budget_only]: `physics_shadow_5` − `proxy_addend10`: +3.42 €/day [-2.13, 8.39]
- W2 → W3 [budget_only]: `physics_shadow_5` − `physics_bank_cap`: +2.92 €/day [-2.05, 6.76]
- W1+W2 → W3 [all]: `const_addend_tuned` − `proxy_addend10`: -4.84 €/day [-8.12, -1.39]
- W1+W2 → W3 [all]: `const_addend_tuned` − `physics_bank_cap`: -5.34 €/day [-7.91, -3.31]
- W1+W2 → W3 [budget_only]: `physics_shadow_5` − `proxy_addend10`: +3.42 €/day [-2.13, 8.39]
- W1+W2 → W3 [budget_only]: `physics_shadow_5` − `physics_bank_cap`: +2.92 €/day [-2.05, 6.76]

![EFC OOS](efc_oos.png)
