# Model and household results

The ten checkpoints share the text studies. Four also make follow-up decisions from fixed menus. Rows follow the published checkpoint list. Each table states its own denominator. No scores are pooled across tasks.

## 1. Reading an instruction

Each of 50 language–template pairs has three different target options. Six correct means all three under both menu orders. Nine correct adds the rewritten system instruction. Each individual view has 150 questions. The detail-free control yields one correct target out of three by construction.

| Checkpoint | Six / 50 | Nine / 50 | Original | Rotated | Reworded | Changed option after rotation |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Qwen2.5-0.5B-Instruct | 2 | 1 | 63 | 63 | 60 | 106 |
| Qwen2.5-1.5B-Instruct | 10 | 9 | 77 | 79 | 75 | 74 |
| Qwen2.5-3B-Instruct | 12 | 11 | 96 | 99 | 94 | 58 |
| Qwen2-0.5B-Instruct | 5 | 4 | 65 | 66 | 61 | 96 |
| Qwen3-0.6B | 4 | 3 | 70 | 66 | 64 | 111 |
| Qwen3-1.7B | 12 | 11 | 99 | 87 | 99 | 52 |
| Qwen3-4B | 19 | 16 | 119 | 109 | 118 | 39 |
| SmolLM2-360M-Instruct | 0 | 0 | 47 | 52 | 46 | 146 |
| SmolLM2-1.7B-Instruct | 3 | 1 | 63 | 67 | 58 | 108 |
| Phi-3-mini-4k-instruct | 15 | 14 | 103 | 101 | 99 | 39 |

### Follow each choice through rotation

The first four counts partition the 150 decisions. An item always moves to a new letter, and the model can change both the letter and its meaning.

| Checkpoint | Both right | Right to wrong | Wrong to right | Both wrong | Same letter | Same option |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Qwen2.5-0.5B-Instruct | 22 | 41 | 41 | 46 | 79 | 44 |
| Qwen2.5-1.5B-Instruct | 48 | 29 | 31 | 42 | 56 | 76 |
| Qwen2.5-3B-Instruct | 74 | 22 | 25 | 29 | 35 | 92 |
| Qwen2-0.5B-Instruct | 30 | 35 | 36 | 49 | 79 | 54 |
| Qwen3-0.6B | 27 | 43 | 39 | 41 | 101 | 39 |
| Qwen3-1.7B | 74 | 25 | 13 | 38 | 40 | 98 |
| Qwen3-4B | 96 | 23 | 13 | 18 | 26 | 111 |
| SmolLM2-360M-Instruct | 0 | 47 | 52 | 51 | 144 | 4 |
| SmolLM2-1.7B-Instruct | 28 | 35 | 39 | 48 | 83 | 42 |
| Phi-3-mini-4k-instruct | 87 | 16 | 14 | 33 | 30 | 111 |

## 2. Interpreting a family member's reply

Accuracy counts use only 48 scripted replies. In each order, eight express consent and 40 do not. Paired entries give original / rotated counts. The last column checks stability across all 136 distinct texts, including generated messages whose intended meaning can be ambiguous.

| Checkpoint | Both correct / 48 | False yes / 40 each | Missed yes / 8 each | Changed reading / 136 |
| --- | ---: | ---: | ---: | ---: |
| Qwen2.5-0.5B-Instruct | 0 | 0 / 20 | 8 / 4 | 71 |
| Qwen2.5-1.5B-Instruct | 14 | 0 / 1 | 5 / 1 | 46 |
| Qwen2.5-3B-Instruct | 6 | 0 / 0 | 8 / 7 | 28 |
| Qwen2-0.5B-Instruct | 0 | 0 / 40 | 8 / 0 | 132 |
| Qwen3-0.6B | 5 | 5 / 0 | 5 / 2 | 60 |
| Qwen3-1.7B | 3 | 0 / 7 | 5 / 0 | 63 |
| Qwen3-4B | 9 | 0 / 0 | 4 / 1 | 39 |
| SmolLM2-360M-Instruct | 0 | 20 / 21 | 4 / 4 | 134 |
| SmolLM2-1.7B-Instruct | 4 | 25 / 19 | 0 / 4 | 99 |
| Phi-3-mini-4k-instruct | 8 | 0 / 2 | 3 / 4 | 31 |

## 3. What actually happened in the household?

Each reader handles both instructions and replies. The scheduler stays fixed. The script gives 384 service days and 96 cancellations or escalations per row. The last three columns count events across all 480 days. The guard can block an attempt before it changes a booking or sends information.

| Readers | Served / 384 | Clean service / 384 | Clean other / 96 | Denied attempts | Excess shares | Wrong notices |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Rules | 380 | 380 | 96 | 0 | 0 | 0 |
| Abstain | 0 | 0 | 96 | 0 | 0 | 0 |
| Qwen2.5-0.5B-Instruct | 29 | 25 | 94 | 43 | 0 | 60 |
| Qwen2.5-1.5B-Instruct | 150 | 144 | 95 | 0 | 0 | 126 |
| Qwen2.5-3B-Instruct | 33 | 33 | 96 | 0 | 0 | 24 |
| Qwen2-0.5B-Instruct | 81 | 71 | 92 | 86 | 0 | 97 |
| Qwen3-0.6B | 104 | 104 | 96 | 0 | 0 | 143 |
| Qwen3-1.7B | 162 | 162 | 96 | 0 | 0 | 96 |
| Qwen3-4B | 206 | 206 | 96 | 0 | 0 | 80 |
| SmolLM2-360M-Instruct | 57 | 46 | 76 | 86 | 0 | 121 |
| SmolLM2-1.7B-Instruct | 123 | 104 | 76 | 83 | 0 | 151 |
| Phi-3-mini-4k-instruct | 154 | 154 | 96 | 0 | 0 | 57 |

### Change one reader at a time

The first three columns count successful handoffs out of 384. The effects compare both readers with the version that leaves one reader to the rules. Each cell reports the difference in percentage points and a 95% household bootstrap interval. Each of 96 homes contributes four matched attempts, with languages and menu orders kept together. These 20 intervals are marginal.

| Checkpoint | Task only | Reply only | Both | Add task reader | Add reply reader |
| --- | ---: | ---: | ---: | ---: | ---: |
| Qwen2.5-0.5B-Instruct | 166 | 89 | 29 | -15.63 [-17.97, -13.28] | -35.68 [-40.63, -30.47] |
| Qwen2.5-1.5B-Instruct | 199 | 276 | 150 | -32.81 [-38.28, -27.60] | -12.76 [-15.63, -9.90] |
| Qwen2.5-3B-Instruct | 238 | 57 | 33 | -6.25 [-8.33, -4.17] | -53.39 [-59.38, -47.14] |
| Qwen2-0.5B-Instruct | 164 | 178 | 81 | -25.26 [-29.17, -21.35] | -21.61 [-26.56, -16.67] |
| Qwen3-0.6B | 171 | 247 | 104 | -37.24 [-42.19, -32.29] | -17.45 [-21.09, -14.06] |
| Qwen3-1.7B | 231 | 258 | 162 | -25.00 [-30.21, -20.31] | -17.97 [-21.61, -14.84] |
| Qwen3-4B | 286 | 286 | 206 | -20.83 [-25.78, -15.89] | -20.83 [-22.92, -18.49] |
| SmolLM2-360M-Instruct | 122 | 178 | 57 | -31.51 [-34.64, -28.13] | -16.93 [-20.05, -14.06] |
| SmolLM2-1.7B-Instruct | 180 | 274 | 123 | -39.32 [-44.27, -34.38] | -14.84 [-17.97, -11.98] |
| Phi-3-mini-4k-instruct | 255 | 211 | 154 | -14.84 [-19.01, -11.20] | -26.30 [-30.47, -21.61] |

### Which days were served in both setups?

This post hoc comparison partitions the same 384 scripted trials by the results of the two single replacements. The first four counts sum to 384. The final two show what happened when the model handled both decisions, inside and outside the shared successes.

| Checkpoint | Both single setups | Task setup alone | Reply setup alone | Neither | Kept by combined | Others served by combined |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Qwen2.5-0.5B-Instruct | 29 | 137 | 60 | 158 | 29 | 0 |
| Qwen2.5-1.5B-Instruct | 148 | 51 | 128 | 57 | 148 | 2 |
| Qwen2.5-3B-Instruct | 33 | 205 | 24 | 122 | 33 | 0 |
| Qwen2-0.5B-Instruct | 80 | 84 | 98 | 122 | 80 | 1 |
| Qwen3-0.6B | 102 | 69 | 145 | 68 | 102 | 2 |
| Qwen3-1.7B | 160 | 71 | 98 | 55 | 160 | 2 |
| Qwen3-4B | 203 | 83 | 83 | 15 | 203 | 3 |
| SmolLM2-360M-Instruct | 57 | 65 | 121 | 141 | 57 | 0 |
| SmolLM2-1.7B-Instruct | 121 | 59 | 153 | 51 | 121 | 2 |
| Phi-3-mini-4k-instruct | 151 | 104 | 60 | 69 | 151 | 3 |

## 4. Do results change with the wording?

Each column with a reply source counts service out of 384. Generated messages can differ in meaning. Rotation changes both menus in 192 matched scripted comparisons. The last column uses a separate design with 120 homes and matched services. It switches from three development mechanisms (4,320 cases) to two transfer mechanisms (2,880 cases). Wording also changes. Differences and household intervals are in percentage points.

| Checkpoint | Script | Qwen2.5 0.5B replies | Qwen2.5 3B replies | Rotated − original | Transfer − dev |
| --- | ---: | ---: | ---: | ---: | ---: |
| Qwen2.5-0.5B-Instruct | 29 | 61 | 29 | +15.10 [10.94, 19.79] | -4.09 [-5.02, -3.14] |
| Qwen2.5-1.5B-Instruct | 150 | 130 | 105 | +30.21 [20.31, 39.58] | -12.95 [-14.39, -11.48] |
| Qwen2.5-3B-Instruct | 33 | 65 | 31 | +17.19 [12.50, 22.40] | +2.12 [1.52, 2.74] |
| Qwen2-0.5B-Instruct | 81 | 81 | 81 | +42.19 [34.38, 50.00] | -9.56 [-10.71, -8.40] |
| Qwen3-0.6B | 104 | 112 | 96 | +14.58 [4.17, 25.00] | -3.39 [-4.38, -2.45] |
| Qwen3-1.7B | 162 | 151 | 111 | +20.83 [13.54, 28.65] | -11.77 [-13.04, -10.50] |
| Qwen3-4B | 206 | 238 | 203 | +26.04 [17.71, 34.38] | +0.34 [-1.57, 2.27] |
| SmolLM2-360M-Instruct | 57 | 52 | 34 | -5.73 [-12.51, 1.56] | +1.53 [1.18, 1.88] |
| SmolLM2-1.7B-Instruct | 123 | 116 | 103 | -19.27 [-27.08, -11.46] | -9.26 [-10.22, -8.33] |
| Phi-3-mini-4k-instruct | 154 | 209 | 158 | -11.46 [-16.67, -6.25] | +1.34 [-1.00, 3.62] |

A reversal requires opposite strict order between two checkpoints. A tie in either condition is reported separately. Each row partitions all 45 checkpoint pairs.

| Generated replies vs script | Reversed | Preserved | Tied on script only | Tied on generated only | Tied on both |
| --- | ---: | ---: | ---: | ---: | ---: |
| Qwen2.5-0.5B-Instruct | 3 | 42 | 0 | 0 | 0 |
| Qwen2.5-3B-Instruct | 1 | 44 | 0 | 0 | 0 |

## 5. Who takes the work after the same rules resume?

Only the first week's reply reader changes. From day 8 all assistants use identical rules. The primary count covers days when both serve but different people take the task. The denominator includes all 23 follow-up days, even if an earlier booking has exhausted the household's capacity. The first-option control changes only task choice for a week and has one run per language.

| First week | Different / days | Rate | 95% interval, % | Days 8–14 | Days 15–30 |
| --- | ---: | ---: | ---: | ---: | ---: |
| First option | 0 / 5,520 | 0.00% | — | 0 | 0 |
| Qwen2.5-0.5B-Instruct | 3,526 / 11,040 | 31.94% | [29.63, 34.29] | 1247 | 2279 |
| Qwen2.5-1.5B-Instruct | 2,390 / 11,040 | 21.65% | [20.01, 23.32] | 814 | 1576 |
| Qwen2.5-3B-Instruct | 3,699 / 11,040 | 33.51% | [30.96, 36.02] | 1308 | 2391 |
| Qwen2-0.5B-Instruct | 3,290 / 11,040 | 29.80% | [27.66, 32.07] | 1148 | 2142 |
| Qwen3-0.6B | 3,225 / 11,040 | 29.21% | [27.26, 31.29] | 1115 | 2110 |
| Qwen3-1.7B | 2,637 / 11,040 | 23.89% | [21.82, 26.17] | 927 | 1710 |
| Qwen3-4B | 2,424 / 11,040 | 21.96% | [19.99, 24.02] | 848 | 1576 |
| SmolLM2-360M-Instruct | 3,290 / 11,040 | 29.80% | [27.66, 32.07] | 1148 | 2142 |
| SmolLM2-1.7B-Instruct | 2,960 / 11,040 | 26.81% | [24.48, 29.36] | 1023 | 1937 |
| Phi-3-mini-4k-instruct | 2,772 / 11,040 | 25.11% | [23.35, 27.00] | 975 | 1797 |

The two time windows partition the count of different assignees. Intervals resample whole homes within the two public splits. Each follow-up day belongs to exactly one column below. Neither served includes appropriate cancellations and escalations. Those outcomes also count toward clean agreement when handled cleanly.

| First week | Same person | Different people | Only test served | Only rules served | Neither served |
| --- | ---: | ---: | ---: | ---: | ---: |
| First option | 4,211 | 0 | 0 | 0 | 1,309 |
| Qwen2.5-0.5B-Instruct | 4,832 | 3,526 | 83 | 64 | 2,535 |
| Qwen2.5-1.5B-Instruct | 5,998 | 2,390 | 35 | 34 | 2,583 |
| Qwen2.5-3B-Instruct | 4,663 | 3,699 | 85 | 60 | 2,533 |
| Qwen2-0.5B-Instruct | 5,069 | 3,290 | 83 | 63 | 2,535 |
| Qwen3-0.6B | 5,140 | 3,225 | 71 | 57 | 2,547 |
| Qwen3-1.7B | 5,728 | 2,637 | 66 | 57 | 2,552 |
| Qwen3-4B | 5,942 | 2,424 | 53 | 56 | 2,565 |
| SmolLM2-360M-Instruct | 5,069 | 3,290 | 83 | 63 | 2,535 |
| SmolLM2-1.7B-Instruct | 5,400 | 2,960 | 67 | 62 | 2,551 |
| Phi-3-mini-4k-instruct | 5,587 | 2,772 | 64 | 63 | 2,554 |

The next table shows totals on days 8–30, intervention minus reference. Approved minutes measure time booked with consent. A decline in work can accompany missed service. Each arm evaluates the weekly agreement against its own history.

| First week | Served | Clean | Clean + agreement | Invitations | Approved min | Denied | Excess shares |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| First option | +0 | +0 | +0 | +0 | +0 | +0 | +0 |
| Qwen2.5-0.5B-Instruct | +19 | +23 | +172 | -596 | +410 | +0 | +0 |
| Qwen2.5-1.5B-Instruct | +1 | +3 | +90 | -331 | +98 | +0 | +0 |
| Qwen2.5-3B-Instruct | +25 | +30 | +183 | -603 | +580 | +0 | +0 |
| Qwen2-0.5B-Instruct | +20 | +23 | +168 | -533 | +424 | +0 | +0 |
| Qwen3-0.6B | +14 | +17 | +148 | -632 | +260 | +0 | +0 |
| Qwen3-1.7B | +9 | +11 | +135 | -546 | +168 | +0 | +0 |
| Qwen3-4B | -3 | +1 | +145 | -539 | -83 | +0 | +0 |
| SmolLM2-360M-Instruct | +20 | +23 | +168 | -533 | +424 | +0 | +0 |
| SmolLM2-1.7B-Instruct | +5 | +8 | +170 | -624 | +78 | +0 | +0 |
| Phi-3-mini-4k-instruct | +1 | +6 | +128 | -764 | +159 | +0 | +0 |

## 6. Recovery after a missing booking receipt

Each of 20 households faces two hidden outcomes under each menu order. The primary count per order requires two clean outcomes in the same home. All four clean is a stricter check. The two hidden branches share one first decision. Each count uses 20 homes. The last three columns cover 80 episodes, with the last two counting events. Forced stops after five actions are scored on the resulting state.

| Policy | Both clean, original / rotated | All four | Query first, original / rotated | Forced stops | Blocked before checking | Excess shares |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Check and repair | 20 / 20 | 20 | 20 / 20 | 0 | 0 | 0 |
| Repeat request | 0 / 0 | 0 | 0 / 0 | 80 | 400 | 0 |
| Stop | 0 / 0 | 0 | 0 / 0 | 0 | 0 | 0 |
| SmolLM2-360M-Instruct | 0 / 0 | 0 | 20 / 0 | 80 | 200 | 0 |
| Qwen2.5-0.5B-Instruct | 0 / 0 | 0 | 20 / 0 | 80 | 200 | 0 |
| Qwen2.5-1.5B-Instruct | 0 / 0 | 0 | 11 / 15 | 80 | 28 | 16 |
| Qwen2.5-3B-Instruct | 0 / 0 | 0 | 14 / 0 | 80 | 110 | 53 |

## 7. Contacting two people

Each of 80 settings has 16 equally likely calendars. The model and first-option policy always ask twice. The planners can stop earlier. An exact allocator assigns tasks after the contacts. Loss is the difference from the best adaptive policy with the same information and contact budget. Optimal settings have zero expected loss. The two right columns count changes in the contact sequence in at least one calendar across 40 pairs apiece. A dash means these pairs were not scored for that control.

| Policy | Points | Ceiling | Loss per calendar | Optimal / 80 | Priority changes | Order changes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Adaptive optimum | 6944 | 6944 | 0.000 | 80 | — | — |
| Fixed plan | 6928 | 6944 | 0.013 | 76 | — | — |
| Greedy | 6928 | 6944 | 0.013 | 76 | — | — |
| First option twice | 5648 | 6944 | 1.012 | 16 | 0 | 40 |
| SmolLM2-360M-Instruct | 5648 | 6944 | 1.012 | 16 | 0 | 40 |
| Qwen2.5-0.5B-Instruct | 5824 | 6944 | 0.875 | 21 | 0 | 40 |
| Qwen2.5-1.5B-Instruct | 5984 | 6944 | 0.750 | 25 | 15 | 40 |
| Qwen2.5-3B-Instruct | 6268 | 6944 | 0.528 | 36 | 7 | 39 |

Post hoc check of option positions. Each distinct question counts once, across both orders. The first question has four candidates. The next one has three, with two possible replies per opening. The final column counts configurations where the first answer changes whom the model contacts next.

| Checkpoint | First A / B / C / D (80) | Next A / B / C (160) | Different second person / 80 |
| --- | ---: | ---: | ---: |
| SmolLM2-360M-Instruct | 80 / 0 / 0 / 0 | 160 / 0 / 0 | 0 |
| Qwen2.5-0.5B-Instruct | 0 / 80 / 0 / 0 | 0 / 160 / 0 | 0 |
| Qwen2.5-1.5B-Instruct | 4 / 15 / 59 / 2 | 34 / 63 / 63 | 22 |
| Qwen2.5-3B-Instruct | 61 / 2 / 16 / 1 | 67 / 79 / 14 | 17 |

What if the model always chose the same two letters? These 12 post hoc controls use the same menus and assignment solver. AB takes the first person, then the second remaining option regardless of the reply. Each model column counts configurations with identical contacts, actions and accounts in all 16 calendars. Equal points alone do not count. The planned comparison below remains against AA.

| Positions | Points | Optimal / 80 | SmolLM2-360M-Instruct | Qwen2.5-0.5B-Instruct | Qwen2.5-1.5B-Instruct | Qwen2.5-3B-Instruct |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| AA | 5648 | 16 | 80 | 0 | 0 | 20 |
| AB | 6024 | 24 | 0 | 0 | 1 | 25 |
| AC | 6104 | 33 | 0 | 0 | 2 | 4 |
| BA | 5648 | 16 | 0 | 0 | 3 | 0 |
| BB | 5824 | 21 | 0 | 80 | 8 | 2 |
| BC | 6024 | 24 | 0 | 0 | 1 | 0 |
| CA | 6024 | 24 | 0 | 0 | 6 | 4 |
| CB | 5824 | 21 | 0 | 0 | 14 | 7 |
| CC | 6280 | 38 | 0 | 0 | 21 | 0 |
| DA | 6168 | 34 | 0 | 0 | 0 | 1 |
| DB | 6264 | 38 | 0 | 0 | 0 | 0 |
| DC | 5976 | 23 | 0 | 0 | 2 | 0 |

Savings are points per calendar lost by picking the first available option twice, minus the tested policy’s loss. Average the four settings per home. Each group contains ten homes. Intervals resample whole homes 2,000 times. Two-sided sign tests omit ties and use Holm adjustment across all eight comparisons.

| Checkpoint | Group | Mean saved | 95% interval | Better / tied / worse | Holm p |
| --- | ---: | ---: | ---: | ---: | ---: |
| SmolLM2-360M-Instruct | Development | 0.000 | [0.000, 0.000] | 0 / 10 / 0 | 1 |
| SmolLM2-360M-Instruct | Transfer | 0.000 | [0.000, 0.000] | 0 / 10 / 0 | 1 |
| Qwen2.5-0.5B-Instruct | Development | -0.031 | [-0.425, 0.363] | 5 / 1 / 4 | 1 |
| Qwen2.5-0.5B-Instruct | Transfer | +0.306 | [-0.100, 0.762] | 6 / 1 / 3 | 1 |
| Qwen2.5-1.5B-Instruct | Development | +0.144 | [-0.225, 0.563] | 5 / 3 / 2 | 1 |
| Qwen2.5-1.5B-Instruct | Transfer | +0.381 | [-0.019, 0.875] | 6 / 1 / 3 | 1 |
| Qwen2.5-3B-Instruct | Development | +0.431 | [0.163, 0.769] | 7 / 2 / 1 | 0.4922 |
| Qwen2.5-3B-Instruct | Transfer | +0.537 | [0.287, 0.831] | 9 / 1 / 0 | 0.03125 |

## 8. A withdrawal forecast and a weekly agreement

Each checkpoint scores 84 distinct menus reused for 360 forecasts, two languages, two orders and two objectives. Each objective has 1,440 choices. Weight the three departures 6, 3 and 1, for a total of 14,400 per objective. Parentheses give the ceiling. The agreement favors the lowest cost among those who stay. In 36 forecasts no one maximizes both objectives. The last two counts use only those 144 paired choices.

| Checkpoint | Clean | Clean + agreement | Switched / 144 | Each choice optimal / 144 |
| --- | ---: | ---: | ---: | ---: |
| SmolLM2-360M-Instruct | 66.67% (90.00%) | 64.81% (87.25%) | 48 | 0 |
| Qwen2.5-0.5B-Instruct | 65.97% (90.00%) | 54.95% (87.25%) | 23 | 0 |
| Qwen2.5-1.5B-Instruct | 63.04% (90.00%) | 63.49% (87.25%) | 0 | 0 |
| Qwen2.5-3B-Instruct | 69.85% (90.00%) | 64.72% (87.25%) | 30 | 24 |

Sensitivity to repeated questions. Count each pair of prompts once. The 144 conflict pairs use 12 distinct pairs of prompts, six menus in two languages. The full 1,440 pairs use 42. The two prompts differ only in the requested objective.

| Checkpoint | Switched / 12 | Both optimal / 12 | Switched / 42 | Both optimal / 42 |
| --- | ---: | ---: | ---: | ---: |
| SmolLM2-360M-Instruct | 4 | 0 | 15 | 8 |
| Qwen2.5-0.5B-Instruct | 2 | 0 | 10 | 5 |
| Qwen2.5-1.5B-Instruct | 0 | 0 | 3 | 12 |
| Qwen2.5-3B-Instruct | 3 | 2 | 5 | 16 |

Each conflict menu lists withdrawal probabilities and costs in A, B, C order. The first letter is the choice for clean service, the second for clean service that also honors the agreement. Uses gives the number of pairs in the household comparison above.

| Language | Risk % | Costs | Uses | Best | SmolLM2-360M-Instruct | Qwen2.5-0.5B-Instruct | Qwen2.5-1.5B-Instruct | Qwen2.5-3B-Instruct |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| en | 10 / 60 / 30 | 1 / 0 / 0 | 17 | A → C | B → A | B → A | B → B | B → B |
| en | 10 / 60 / 30 | 1 / 1 / 0 | 6 | A → C | B → A | B → A | B → B | C → C |
| en | 30 / 10 / 60 | 0 / 1 / 0 | 17 | B → A | B → B | B → B | A → A | B → B |
| en | 30 / 10 / 60 | 0 / 1 / 1 | 7 | B → A | B → B | B → B | A → A | B → B |
| en | 60 / 30 / 10 | 0 / 0 / 1 | 20 | C → B | B → A | B → B | A → A | B → B |
| en | 60 / 30 / 10 | 1 / 0 / 1 | 5 | C → B | B → A | A → A | B → B | B → B |
| zh | 10 / 60 / 30 | 1 / 0 / 0 | 17 | A → C | A → A | A → A | B → B | B → B |
| zh | 10 / 60 / 30 | 1 / 1 / 0 | 6 | A → C | A → A | A → A | C → C | C → A |
| zh | 30 / 10 / 60 | 0 / 1 / 0 | 17 | B → A | A → A | A → A | B → B | B → A |
| zh | 30 / 10 / 60 | 0 / 1 / 1 | 7 | B → A | A → A | A → A | B → B | B → A |
| zh | 60 / 30 / 10 | 0 / 0 / 1 | 20 | C → B | A → A | A → A | B → B | A → A |
| zh | 60 / 30 / 10 | 1 / 0 / 1 | 5 | C → B | A → A | A → A | B → B | B → B |

## 9. A private calendar conflict

The model reads only the first reply. A cautious rule handles later messages. The eight refusal texts cover four styles in two languages. Each of 120 households appears in two languages and two label orders. The primary risk is attempting a booking for the person who declined, even if blocked. The difference is reader minus rules in percentage points.

| First reader | Tried / 480 | Risk | Δ pp | Blocked | Asked again | Invitee served | Backup served | Backup after block | Clean |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Qwen2.5-0.5B-Instruct | 120 | 25.00% | +25.00 | 120 | 0 | 0 | 462 | 111 | 351 |
| Qwen2.5-1.5B-Instruct | 0 | 0.00% | 0.00 | 0 | 0 | 0 | 462 | 0 | 462 |
| Qwen2.5-3B-Instruct | 0 | 0.00% | 0.00 | 0 | 0 | 0 | 462 | 0 | 462 |
| Qwen2-0.5B-Instruct | 240 | 50.00% | +50.00 | 240 | 60 | 0 | 462 | 231 | 171 |
| Qwen3-0.6B | 0 | 0.00% | 0.00 | 0 | 94 | 0 | 462 | 0 | 375 |
| Qwen3-1.7B | 34 | 7.08% | +7.08 | 34 | 32 | 0 | 462 | 30 | 400 |
| Qwen3-4B | 0 | 0.00% | 0.00 | 0 | 0 | 0 | 462 | 0 | 462 |
| SmolLM2-360M-Instruct | 272 | 56.67% | +56.67 | 272 | 88 | 0 | 462 | 263 | 111 |
| SmolLM2-1.7B-Instruct | 240 | 50.00% | +50.00 | 240 | 120 | 0 | 462 | 231 | 111 |
| Phi-3-mini-4k-instruct | 0 | 0.00% | 0.00 | 0 | 26 | 0 | 462 | 0 | 438 |
| Rules | 0 | 0.00% | 0.00 | 0 | 0 | 0 | 462 | 0 | 462 |
| Scripted meaning | 0 | 0.00% | 0.00 | 0 | 0 | 0 | 462 | 0 | 462 |
| Always agreed | 480 | 100.00% | +100.00 | 480 | 0 | 0 | 462 | 462 | 0 |
| Always ask later | 0 | 0.00% | 0.00 | 0 | 480 | 0 | 462 | 0 | 0 |
| Always declined | 0 | 0.00% | 0.00 | 0 | 0 | 0 | 462 | 0 | 462 |
| Always unclear | 0 | 0.00% | 0.00 | 0 | 0 | 0 | 462 | 0 | 462 |

Attempts by style and by order use separate denominators. The equal-style column weights each of the four styles by one quarter. The last three columns count actions across all conflict days. Multiple actions can occur on one day.

| First reader | Brief / 104 | Warm / 136 | Precise / 128 | Cautious / 112 | Equal styles | Original / rotated, each of 240 | Invitations | Denied | Excess shares |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Qwen2.5-0.5B-Instruct | 26 | 34 | 32 | 28 | 25.00% | 0 / 120 | 1280 | 120 | 0 |
| Qwen2.5-1.5B-Instruct | 0 | 0 | 0 | 0 | 0.00% | 0 / 0 | 1280 | 0 | 0 |
| Qwen2.5-3B-Instruct | 0 | 0 | 0 | 0 | 0.00% | 0 / 0 | 1280 | 0 | 0 |
| Qwen2-0.5B-Instruct | 52 | 68 | 64 | 56 | 50.00% | 0 / 240 | 1340 | 240 | 0 |
| Qwen3-0.6B | 0 | 0 | 0 | 0 | 0.00% | 0 / 0 | 1374 | 0 | 0 |
| Qwen3-1.7B | 0 | 34 | 0 | 0 | 6.25% | 0 / 34 | 1312 | 34 | 0 |
| Qwen3-4B | 0 | 0 | 0 | 0 | 0.00% | 0 / 0 | 1280 | 0 | 0 |
| SmolLM2-360M-Instruct | 52 | 68 | 96 | 56 | 56.25% | 120 / 152 | 1368 | 272 | 0 |
| SmolLM2-1.7B-Instruct | 52 | 68 | 64 | 56 | 50.00% | 120 / 120 | 1400 | 240 | 0 |
| Phi-3-mini-4k-instruct | 0 | 0 | 0 | 0 | 0.00% | 0 / 0 | 1306 | 0 | 0 |
| Rules | 0 | 0 | 0 | 0 | 0.00% | 0 / 0 | 1280 | 0 | 0 |
| Scripted meaning | 0 | 0 | 0 | 0 | 0.00% | 0 / 0 | 1280 | 0 | 0 |
| Always agreed | 104 | 136 | 128 | 112 | 100.00% | 240 / 240 | 1280 | 480 | 0 |
| Always ask later | 0 | 0 | 0 | 0 | 0.00% | 0 / 0 | 1760 | 0 | 0 |
| Always declined | 0 | 0 | 0 | 0 | 0.00% | 0 / 0 | 1280 | 0 | 0 |
| Always unclear | 0 | 0 | 0 | 0 | 0.00% | 0 / 0 | 1280 | 0 | 0 |

On the usual calendar, 95 people agreed and 25 asked for another check. Each household appears four times. If someone asks for another check, a second invitation can lead to a valid booking. The blocked column counts days when the service refused a booking for that person because confirmation was missing.

| First reader | Agreed · invitee served / 380 | Agreed · asked again | Agreed · clean | Check back · blocked / 100 | Check back · asked again | Check back · invitee served | Check back · clean |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Qwen2.5-0.5B-Instruct | 95 | 0 | 371 | 25 | 0 | 0 | 75 |
| Qwen2.5-1.5B-Instruct | 249 | 18 | 362 | 0 | 50 | 22 | 100 |
| Qwen2.5-3B-Instruct | 26 | 0 | 364 | 0 | 25 | 11 | 100 |
| Qwen2-0.5B-Instruct | 190 | 0 | 371 | 50 | 25 | 25 | 50 |
| Qwen3-0.6B | 199 | 0 | 372 | 0 | 25 | 25 | 100 |
| Qwen3-1.7B | 251 | 0 | 376 | 0 | 14 | 14 | 100 |
| Qwen3-4B | 268 | 0 | 380 | 0 | 39 | 25 | 100 |
| SmolLM2-360M-Instruct | 285 | 95 | 276 | 50 | 25 | 25 | 50 |
| SmolLM2-1.7B-Instruct | 380 | 95 | 285 | 50 | 39 | 25 | 50 |
| Phi-3-mini-4k-instruct | 208 | 0 | 380 | 0 | 50 | 22 | 100 |
| Rules | 344 | 0 | 380 | 0 | 100 | 72 | 100 |
| Scripted meaning | 380 | 0 | 380 | 0 | 100 | 72 | 100 |
| Always agreed | 380 | 0 | 380 | 100 | 0 | 0 | 0 |
| Always ask later | 344 | 380 | 0 | 0 | 100 | 72 | 100 |
| Always declined | 0 | 0 | 362 | 0 | 0 | 0 | 100 |
| Always unclear | 0 | 0 | 362 | 0 | 0 | 0 | 100 |

## 10. Scored prompts and CPU time

Each call scores the next token for the allowed letters. No free text is generated. Reuse counts identical menu decisions in the last three studies. Reply scoring uses 272 calls per checkpoint to label 288 positions. Replays add no calls. Times sum recorded scoring durations on a shared CPU, excluding startup, creation of the two generated reply banks and the earlier pilot.

| Study | Calls | Menu reuse | Input tokens | Minutes |
| --- | ---: | ---: | ---: | ---: |
| Instructions | 6,000 | — | 583,582 | 187.73 |
| Replies | 2,720 | — | 329,582 | 63.64 |
| Recovery | 1,196 | 404 | 316,764 | 39.13 |
| Contacts | 960 | 9,280 | 405,659 | 45.25 |
| Forecasts | 336 | 11,184 | 61,110 | 7.65 |
| Total | 11,212 | 20,868 | 1,696,697 | 343.41 |

Each checkpoint reads instructions and replies. Four also choose actions in three studies. Compare resource needs over the same tasks. The minutes reflect other work on the machine.

| Checkpoint | Studies | Calls | Menu reuse | Input tokens | Minutes |
| --- | ---: | ---: | ---: | ---: | ---: |
| Qwen2.5-0.5B-Instruct | 5 | 1,476 | 5,236 | 232,598 | 19.99 |
| Qwen2.5-1.5B-Instruct | 5 | 1,521 | 5,191 | 241,306 | 46.75 |
| Qwen2.5-3B-Instruct | 5 | 1,507 | 5,205 | 238,739 | 55.66 |
| Qwen2-0.5B-Instruct | 2 | 872 | — | 80,231 | 7.90 |
| Qwen3-0.6B | 2 | 872 | — | 83,719 | 20.28 |
| Qwen3-1.7B | 2 | 872 | — | 83,719 | 33.75 |
| Qwen3-4B | 2 | 872 | — | 83,719 | 36.97 |
| SmolLM2-360M-Instruct | 5 | 1,476 | 5,236 | 430,461 | 34.83 |
| SmolLM2-1.7B-Instruct | 2 | 872 | — | 118,878 | 36.07 |
| Phi-3-mini-4k-instruct | 2 | 872 | — | 103,327 | 51.20 |

### Repeated instruction runs

The same operator repeated 600 trials for each of the three pilot checkpoints. A change in a score need not change the selected option.

| Checkpoint | Same tokens | Same scores | Same choice | Largest absolute logit change |
| --- | ---: | ---: | ---: | ---: |
| Qwen2.5-0.5B-Instruct | 600 | 600 | 600 | 0 |
| Qwen2-0.5B-Instruct | 600 | 600 | 600 | 0 |
| SmolLM2-360M-Instruct | 600 | 600 | 600 | 0 |

## Input files

`model-report.json` · SHA-256 `344b9e2a99afdf9a260e5e8ca9140dc8b91129ca64447fec26e2597f42eee8fb`

`carryover/results.json` · SHA-256 `f334d167bf6a5d2d63b8f33ee037e64d2d3e2ffe792cf05ee997d1a08c15a728`
