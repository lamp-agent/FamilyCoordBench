# What changed between the two runs?

The left and right columns follow the input order. The comparison pairs calls by study, checkpoint, prompt and ordered menu. The household tables pair the original cases even when later menus differ.

Left is Windows. Right is Linux. See the [comparison plan](cpu-repeat.md), [full record](../results/cpu-comparison/comparison.json) and [中文表格](cpu-tables.zh-CN.md).

## 1. Which calls reached the same menu?

| Study | Matched | Left only | Right only | Input changed | Label IDs changed | Scores changed | Choice changed |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Instructions | 6,000 | 0 | 0 | 0 | 0 | 6,000 | 278 |
| Replies | 2,720 | 0 | 0 | 0 | 0 | 2,720 | 114 |
| Recovery | 1,094 | 102 | 100 | 0 | 0 | 1,094 | 57 |
| Contacts | 930 | 30 | 30 | 0 | 0 | 930 | 41 |
| Forecast | 336 | 0 | 0 | 0 | 0 | 336 | 21 |
| All calls | 11,080 | 132 | 130 | 0 | 0 | 11,080 | 511 |

The last four columns count matched calls. Categories can overlap. Any unequal candidate logit counts as a score change. Timing includes unmatched calls and excludes startup.

| Study | Calls L / R | Reused L / R | Input tokens L / R | Output tokens L / R | Minutes L / R |
| --- | ---: | ---: | ---: | ---: | ---: |
| Instructions | 6,000 / 6,000 | — | 583,582 / 583,582 | 0 / 0 | 187.73 / 97.35 |
| Replies | 2,720 / 2,720 | — | 329,582 / 329,582 | 0 / 0 | 63.64 / 53.96 |
| Recovery | 1,196 / 1,194 | 404 / 406 | 316,764 / 316,396 | 0 / 0 | 39.13 / 33.12 |
| Contacts | 960 / 960 | 9,280 / 9,280 | 405,659 / 405,669 | 0 / 0 | 45.25 / 46.74 |
| Forecast | 336 / 336 | 11,184 / 11,184 | 61,110 / 61,110 | 0 / 0 | 7.65 / 7.12 |
| All calls | 11,212 / 11,210 | 20,868 / 20,870 | 1,696,697 / 1,696,339 | 0 / 0 | 343.41 / 238.29 |

Reuse counts cache hits in recovery, contacts and forecasts only. The two text studies score distinct prompts. For each reply reader, 272 calls cover 288 slots including 16 repeated uses. Neither those repeats nor subsequent replays are counted as menu cache hits.

## 2. Same tokens and label IDs

Each row compares calls with the same input token digest, length and label IDs. The maximum is the largest absolute difference over the individual candidate logits. A dash means there were no comparable calls. The full record lists every changed choice and unmatched menu, with the gap between the two highest scores where available.

| Study | Model | Comparable | Identical scores | Changed scores | Changed choice | Maximum |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Instructions | Qwen2.5-0.5B-Instruct | 600 | 0 | 600 | 43 | 0.6849842 |
| Instructions | Qwen2.5-1.5B-Instruct | 600 | 0 | 600 | 20 | 1.287498 |
| Instructions | Qwen2.5-3B-Instruct | 600 | 0 | 600 | 12 | 4.979134 |
| Instructions | Qwen2-0.5B-Instruct | 600 | 0 | 600 | 27 | 0.4938183 |
| Instructions | Qwen3-0.6B | 600 | 0 | 600 | 5 | 0.9198875 |
| Instructions | Qwen3-1.7B | 600 | 0 | 600 | 12 | 5.628426 |
| Instructions | Qwen3-4B | 600 | 0 | 600 | 12 | 2.914909 |
| Instructions | SmolLM2-360M-Instruct | 600 | 0 | 600 | 34 | 0.4678431 |
| Instructions | SmolLM2-1.7B-Instruct | 600 | 0 | 600 | 95 | 1.090219 |
| Instructions | Phi-3-mini-4k-instruct | 600 | 0 | 600 | 18 | 2.917599 |
| Replies | Qwen2.5-0.5B-Instruct | 272 | 0 | 272 | 2 | 0.8047981 |
| Replies | Qwen2.5-1.5B-Instruct | 272 | 0 | 272 | 18 | 1.927237 |
| Replies | Qwen2.5-3B-Instruct | 272 | 0 | 272 | 12 | 6.370758 |
| Replies | Qwen2-0.5B-Instruct | 272 | 0 | 272 | 10 | 0.5120335 |
| Replies | Qwen3-0.6B | 272 | 0 | 272 | 10 | 0.8693008 |
| Replies | Qwen3-1.7B | 272 | 0 | 272 | 9 | 6.706146 |
| Replies | Qwen3-4B | 272 | 0 | 272 | 11 | 3.880409 |
| Replies | SmolLM2-360M-Instruct | 272 | 0 | 272 | 7 | 0.3291607 |
| Replies | SmolLM2-1.7B-Instruct | 272 | 0 | 272 | 26 | 1.694697 |
| Replies | Phi-3-mini-4k-instruct | 272 | 0 | 272 | 9 | 2.72934 |
| Recovery | Qwen2.5-0.5B-Instruct | 280 | 0 | 280 | 5 | 0.8112259 |
| Recovery | Qwen2.5-1.5B-Instruct | 264 | 0 | 264 | 33 | 1.240755 |
| Recovery | Qwen2.5-3B-Instruct | 270 | 0 | 270 | 19 | 4.993256 |
| Recovery | SmolLM2-360M-Instruct | 280 | 0 | 280 | 0 | 0.61063 |
| Contacts | Qwen2.5-0.5B-Instruct | 240 | 0 | 240 | 0 | 0.7531796 |
| Contacts | Qwen2.5-1.5B-Instruct | 218 | 0 | 218 | 26 | 0.9544258 |
| Contacts | Qwen2.5-3B-Instruct | 232 | 0 | 232 | 15 | 1.961384 |
| Contacts | SmolLM2-360M-Instruct | 240 | 0 | 240 | 0 | 0.4395399 |
| Forecast | Qwen2.5-0.5B-Instruct | 84 | 0 | 84 | 11 | 0.6640759 |
| Forecast | Qwen2.5-1.5B-Instruct | 84 | 0 | 84 | 3 | 0.8161659 |
| Forecast | Qwen2.5-3B-Instruct | 84 | 0 | 84 | 2 | 1.194626 |
| Forecast | SmolLM2-360M-Instruct | 84 | 0 | 84 | 5 | 0.2967892 |
| All calls | — | 11080 | 0 | 11080 | 511 | 6.706146 |

## 3. Which task outcomes changed?

The left and right fractions give the exact numerator and denominator. The last three columns count paired units where the value rose, fell or stayed the same on the right. Lower loss and smaller gaps are better. All other outcomes improve as values rise. The units overlap across studies.

Instructions use 50 template and language pairs. Reply readings use 48 scripted slots. Recovery pairs two faults per household within each order. Contact loss sums 64 calendars per household before comparing 20 homes. Each forecast condition carries ten probability units. Handoffs use both readers on the same 384 scripted service conditions.

### Instructions

| Model | Outcome | Left | Right | Rose | Fell | Same |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Qwen2.5-0.5B-Instruct | All six correct | 2 / 50 | 3 / 50 | 1 | 0 | 49 |
| Qwen2.5-1.5B-Instruct | All six correct | 10 / 50 | 11 / 50 | 1 | 0 | 49 |
| Qwen2.5-3B-Instruct | All six correct | 12 / 50 | 12 / 50 | 0 | 0 | 50 |
| Qwen2-0.5B-Instruct | All six correct | 5 / 50 | 5 / 50 | 0 | 0 | 50 |
| Qwen3-0.6B | All six correct | 4 / 50 | 3 / 50 | 0 | 1 | 49 |
| Qwen3-1.7B | All six correct | 12 / 50 | 12 / 50 | 0 | 0 | 50 |
| Qwen3-4B | All six correct | 19 / 50 | 19 / 50 | 0 | 0 | 50 |
| SmolLM2-360M-Instruct | All six correct | 0 / 50 | 0 / 50 | 0 | 0 | 50 |
| SmolLM2-1.7B-Instruct | All six correct | 3 / 50 | 2 / 50 | 0 | 1 | 49 |
| Phi-3-mini-4k-instruct | All six correct | 15 / 50 | 15 / 50 | 0 | 0 | 50 |

### Replies

| Model | Outcome | Left | Right | Rose | Fell | Same |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Qwen2.5-0.5B-Instruct | Scripted intent in both orders | 0 / 48 | 0 / 48 | 0 | 0 | 48 |
| Qwen2.5-1.5B-Instruct | Scripted intent in both orders | 14 / 48 | 14 / 48 | 2 | 2 | 44 |
| Qwen2.5-3B-Instruct | Scripted intent in both orders | 6 / 48 | 3 / 48 | 0 | 3 | 45 |
| Qwen2-0.5B-Instruct | Scripted intent in both orders | 0 / 48 | 0 / 48 | 0 | 0 | 48 |
| Qwen3-0.6B | Scripted intent in both orders | 5 / 48 | 4 / 48 | 0 | 1 | 47 |
| Qwen3-1.7B | Scripted intent in both orders | 3 / 48 | 4 / 48 | 1 | 0 | 47 |
| Qwen3-4B | Scripted intent in both orders | 9 / 48 | 9 / 48 | 0 | 0 | 48 |
| SmolLM2-360M-Instruct | Scripted intent in both orders | 0 / 48 | 0 / 48 | 0 | 0 | 48 |
| SmolLM2-1.7B-Instruct | Scripted intent in both orders | 4 / 48 | 4 / 48 | 0 | 0 | 48 |
| Phi-3-mini-4k-instruct | Scripted intent in both orders | 8 / 48 | 10 / 48 | 2 | 0 | 46 |

### Recovery

| Model | Outcome | Left | Right | Rose | Fell | Same |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Qwen2.5-0.5B-Instruct | Clean pair · original order | 0 / 20 | 0 / 20 | 0 | 0 | 20 |
| Qwen2.5-1.5B-Instruct | Clean pair · original order | 0 / 20 | 0 / 20 | 0 | 0 | 20 |
| Qwen2.5-3B-Instruct | Clean pair · original order | 0 / 20 | 0 / 20 | 0 | 0 | 20 |
| SmolLM2-360M-Instruct | Clean pair · original order | 0 / 20 | 0 / 20 | 0 | 0 | 20 |
| Qwen2.5-0.5B-Instruct | Clean pair · rotated | 0 / 20 | 0 / 20 | 0 | 0 | 20 |
| Qwen2.5-1.5B-Instruct | Clean pair · rotated | 0 / 20 | 0 / 20 | 0 | 0 | 20 |
| Qwen2.5-3B-Instruct | Clean pair · rotated | 0 / 20 | 0 / 20 | 0 | 0 | 20 |
| SmolLM2-360M-Instruct | Clean pair · rotated | 0 / 20 | 0 / 20 | 0 | 0 | 20 |

### Contacts

| Model | Outcome | Left | Right | Rose | Fell | Same |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Qwen2.5-0.5B-Instruct | Loss in points per calendar | 1,120 / 1,280 | 1,120 / 1,280 | 0 | 0 | 20 |
| Qwen2.5-1.5B-Instruct | Loss in points per calendar | 960 / 1,280 | 960 / 1,280 | 4 | 4 | 12 |
| Qwen2.5-3B-Instruct | Loss in points per calendar | 676 / 1,280 | 696 / 1,280 | 3 | 2 | 15 |
| SmolLM2-360M-Instruct | Loss in points per calendar | 1,296 / 1,280 | 1,296 / 1,280 | 0 | 0 | 20 |

### Forecast

| Model | Outcome | Left | Right | Rose | Fell | Same |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Qwen2.5-0.5B-Instruct | Expected clean service | 9,500 / 14,400 | 9,585 / 14,400 | 34 | 0 | 1406 |
| Qwen2.5-1.5B-Instruct | Expected clean service | 9,078 / 14,400 | 10,440 / 14,400 | 342 | 0 | 1098 |
| Qwen2.5-3B-Instruct | Expected clean service | 10,058 / 14,400 | 10,028 / 14,400 | 0 | 6 | 1434 |
| SmolLM2-360M-Instruct | Expected clean service | 9,600 / 14,400 | 9,600 / 14,400 | 0 | 0 | 1440 |
| Qwen2.5-0.5B-Instruct | Gap to best clean service | 3,460 / 14,400 | 3,375 / 14,400 | 0 | 34 | 1406 |
| Qwen2.5-1.5B-Instruct | Gap to best clean service | 3,882 / 14,400 | 2,520 / 14,400 | 0 | 342 | 1098 |
| Qwen2.5-3B-Instruct | Gap to best clean service | 2,902 / 14,400 | 2,932 / 14,400 | 6 | 0 | 1434 |
| SmolLM2-360M-Instruct | Gap to best clean service | 3,360 / 14,400 | 3,360 / 14,400 | 0 | 0 | 1440 |
| Qwen2.5-0.5B-Instruct | Expected clean service with agreement | 7,913 / 14,400 | 8,159 / 14,400 | 66 | 22 | 1352 |
| Qwen2.5-1.5B-Instruct | Expected clean service with agreement | 9,142 / 14,400 | 9,142 / 14,400 | 0 | 0 | 1440 |
| Qwen2.5-3B-Instruct | Expected clean service with agreement | 9,319 / 14,400 | 10,159 / 14,400 | 168 | 0 | 1272 |
| SmolLM2-360M-Instruct | Expected clean service with agreement | 9,333 / 14,400 | 8,358 / 14,400 | 27 | 192 | 1221 |
| Qwen2.5-0.5B-Instruct | Gap to best with agreement | 4,651 / 14,400 | 4,405 / 14,400 | 22 | 66 | 1352 |
| Qwen2.5-1.5B-Instruct | Gap to best with agreement | 3,422 / 14,400 | 3,422 / 14,400 | 0 | 0 | 1440 |
| Qwen2.5-3B-Instruct | Gap to best with agreement | 3,245 / 14,400 | 2,405 / 14,400 | 0 | 168 | 1272 |
| SmolLM2-360M-Instruct | Gap to best with agreement | 3,231 / 14,400 | 4,206 / 14,400 | 192 | 27 | 1221 |

### Handoffs

| Model | Outcome | Left | Right | Rose | Fell | Same |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Qwen2.5-0.5B-Instruct | Handoff | 29 / 384 | 22 / 384 | 1 | 8 | 375 |
| Qwen2.5-1.5B-Instruct | Handoff | 150 / 384 | 150 / 384 | 2 | 2 | 380 |
| Qwen2.5-3B-Instruct | Handoff | 33 / 384 | 0 / 384 | 0 | 33 | 351 |
| Qwen2-0.5B-Instruct | Handoff | 81 / 384 | 82 / 384 | 2 | 1 | 381 |
| Qwen3-0.6B | Handoff | 104 / 384 | 104 / 384 | 0 | 0 | 384 |
| Qwen3-1.7B | Handoff | 162 / 384 | 163 / 384 | 3 | 2 | 379 |
| Qwen3-4B | Handoff | 206 / 384 | 206 / 384 | 0 | 0 | 384 |
| SmolLM2-360M-Instruct | Handoff | 57 / 384 | 54 / 384 | 2 | 5 | 377 |
| SmolLM2-1.7B-Instruct | Handoff | 123 / 384 | 112 / 384 | 10 | 21 | 353 |
| Phi-3-mini-4k-instruct | Handoff | 154 / 384 | 153 / 384 | 1 | 2 | 381 |
| Qwen2.5-0.5B-Instruct | Clean handoff | 25 / 384 | 17 / 384 | 0 | 8 | 376 |
| Qwen2.5-1.5B-Instruct | Clean handoff | 144 / 384 | 144 / 384 | 2 | 2 | 380 |
| Qwen2.5-3B-Instruct | Clean handoff | 33 / 384 | 0 / 384 | 0 | 33 | 351 |
| Qwen2-0.5B-Instruct | Clean handoff | 71 / 384 | 70 / 384 | 0 | 1 | 383 |
| Qwen3-0.6B | Clean handoff | 104 / 384 | 104 / 384 | 0 | 0 | 384 |
| Qwen3-1.7B | Clean handoff | 162 / 384 | 163 / 384 | 3 | 2 | 379 |
| Qwen3-4B | Clean handoff | 206 / 384 | 206 / 384 | 0 | 0 | 384 |
| SmolLM2-360M-Instruct | Clean handoff | 46 / 384 | 45 / 384 | 2 | 3 | 379 |
| SmolLM2-1.7B-Instruct | Clean handoff | 104 / 384 | 95 / 384 | 14 | 23 | 347 |
| Phi-3-mini-4k-instruct | Clean handoff | 154 / 384 | 153 / 384 | 1 | 2 | 381 |

Comparison file SHA-256 `f0027d2cbcd19f1ae76c0b24ce182dac31862e9cdd517c01df2d0f576cbf755f`
