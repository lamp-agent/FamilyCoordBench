# Supplementary semantic answer experiment

The original model label swap strongly changed reported acceptance. In particular SmolLM2 selected A in every position regardless of its meaning. This follow-up was designed after examining those results. The original labels, scores and inferences remain available.

Keep the same 168 candidate situations, model versions, 512-token context and response states. Replace the forced letters with single-token English continuations `Yes` and `No`. Present both instruction orders. In each order store the Yes logit first. Count changes in decision between orders and report total acceptance, impossible promises, and fatigue sensitivity. A constant answer is order-stable but provides no signal about different situations.

For the added `.words` condition, accept if the sum of Yes-minus-No margins across orders is positive and the candidate has a free calendar and no active hard rest boundary. Otherwise decline. Use the same six policies and both branches of all 12 homes. This changes the output vocabulary and instruction wording together. It tests an interface modification, not human realism. No training, threshold fitting, pilot household selection or exclusion of poor results.
