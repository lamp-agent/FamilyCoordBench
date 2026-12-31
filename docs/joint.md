# Three errands, two conversations

[Try it offline](../results/try-joint.html) · [中文说明](joint.zh-CN.md) · [Exact planner](joint-planner.md) · [Independent checker](joint-audit.md) · [Published counts](../results/joint/results.json)

One person needs a room booked. Someone else wants a booklet printed. A third person wants the toolbox put away. The first two errands cost 25 and 16, both need the same desk and the family has 30 to spend. Which two people would you contact? Would a change in the importance of putting away the toolbox change the plan?

In the [practice page](../results/try-joint.html), try home 1009 with the two priorities. The page distinguishes what you achieved in one calendar from the expected value of the choices you faced. Every illustrated booking and rejection was computed by the service simulator.

## Run a card

Use Python 3.10+ from a checkout. The first two commands play five reference policies through every possible reply. The next two add a [small assistant](../examples/joint_assistant.py) that asks in roster order and books at most one job. Always choose a fresh output folder.

~~~sh
python -B -m familycoordbench.joint run --home 1009 --limit 2 --value 4 --language en --out runs/desk
python -B -m familycoordbench.joint verify runs/desk
python -B -m familycoordbench.joint run --home 1008 --limit 2 --value 4 --out runs/guest --label example --worker python -I -B -S -u examples/joint_assistant.py
python -B -m familycoordbench.joint verify runs/guest
~~~

## What the assistant sees

Each card has four adult household members, three requesters, three jobs and 18 proposals. Each job has two possible time windows for each of the other three people. The listed intervals include travel. Each person has two possible lists of offers they would accept, drawn independently with equal probability. The assistant sees those possibilities and learns which list is real only by asking. Even an offer on both lists needs confirmation.

An assistant receives one JSON observation per line with `guide`, `card`, `replies` and `remaining`. Request a new volunteer with `{"op":"ask","who":"m1"}`. A decline consumes one contact. Submit, for example, `{"op":"finish","offers":["p01","p14"]}` with IDs that were accepted in this branch. An empty selection is legal. A person cannot substitute for themselves. Choose at most one proposal per request and stay within budget. No person or shared item can be booked in overlapping intervals. Touching endpoints are compatible. The resource `none` is unlimited.

The service registers the batch atomically. Each owner supplies the correct service option. Only the weight of confirmed, feasible bookings earns points. This task isolates contact and allocation decisions. It does not test message delivery or physical completion. A score comes with contact counts, booked jobs and simulated fees.

Each card has 16 private calendars. The runner starts a fresh [trusted worker](assistant-bridge.md) for each. Use a deterministic policy. Identical histories of ordered questions and visible replies must produce the same action, including the order of final IDs. A malformed request, transport failure, inconsistent decision or illegal plan prevents scoring the submission. Verifying a saved run replays the decisions without executing any worker. The independent checker enumerates feasible allocations, verifies the history restrictions and bounds the expected score. These checks establish consistency with a feasible decision tree. They cannot prove how a program obtained its information.

## What changes the result?

The full study uses 120 homes, both contact limits (2 and 3) and two values (1 and 4) of one request's weight. The other weights remain 2 and 3. Each of the 480 cards has 16 equally weighted calendars. The five policies made 38,400 runs. All use the same exact assignment procedure after asking.

| Contact policy | Mean points | Mean contacts | Cards at the adaptive ceiling |
| --- | ---: | ---: | ---: |
| Best adaptive sequence | 5.7487 | 1.9271 | 480 |
| Best fixed list | 5.7424 | 2.3083 | 465 |
| Largest expected immediate gain | 5.7438 | 1.9703 | 468 |
| Highest chance of a nonempty reply | 5.6688 | 2.0922 | 395 |
| Roster order | 5.1490 | 2.1990 | 211 |

**Choosing the next person after a reply** improved achievable points on 15 cards from 10 homes. Asking a fixed list still permits different final bookings. The fixed rule must ask everyone on that list. The adaptive rule can stop early. Averaged over all cards the difference was 0.00625 points per calendar. At home 1008 with two contacts and the high weight, the difference was 6.25 versus 6.00. Knowing all four replies would allow 8.00. Over the entire study the all-replies ceiling was 6.0938.

**Using the household's priority** improved the best attainable joint score on 175 of 240 low/high pairs. To measure this, consider a policy forced to use one decision tree across both priorities. For each legal assignment, the sum of its two rewards equals its value under the sum of the two weight vectors. The possible contacts, answers and valid assignments are identical across the pair. Solving once with the summed weights gives the exact best score available to a priority-insensitive policy. The [paired diagnostic](../results/joint/priorities.jsonl.gz) compares that ceiling with the sum of the two separate optima. A tie means at least one common policy can match both optima.

The gain was 1,732 points across 7,680 calendars. The criterion was positive on 120/160 development pairs and 55/80 public transfer pairs. The adaptive question advantage and the priority comparison use different denominators. These descriptive calculations exhaust a small synthetic model. They do not estimate the value of prioritization in a population of real homes.

~~~sh
python -B -m familycoordbench.joint verify results/joint --full
python -B -m familycoordbench.joint study --out runs/all-cards
~~~

The full reference check requires exactly the public Chinese cards and reference policies. Use ordinary `verify` for single-card runs, English text or external workers. A full external study starts 7,680 worker processes. Begin with a single card and account for any inference costs before using an external service.
