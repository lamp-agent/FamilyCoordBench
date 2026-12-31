# Whom should a household assistant ask next?

Three requests compete for people's time, a shared budget and equipment. The assistant can contact only two or three of four adults. Each contact confirms all offers that person will accept. The goal is to maximize the sum of weights of the requests that can be booked together.

The [planner](../familycoordbench/joint/planner.py) computes an exact benchmark under the [public card's](../familycoordbench/joint/cards.py) assumptions. The four answers are independent. Each person has two equally likely sets of acceptable offers. An offer can appear in both sets and still requires confirmation. An empty reply consumes one contact.

## A case where the second question matters

Consider the [small example](../tests/test_joint_planner.py) with two contacts. Two trips are worth four points each. Either trip requires the family car. A third, unrelated errand is worth one point. All fees fit the budget.

| Person | Possible replies |
| --- | --- |
| First backup | Can make the first trip early, at one of two nearby times |
| Second backup | Can make the second trip early, at one of two nearby times |
| Alex | Can make either the first trip late or the second trip late, with equal probability |
| Fourth person | Can handle the unrelated errand with probability one half |

Both early trips would need the car at overlapping times. Asking Alex first reveals which trip remains uncovered. Asking the corresponding backup next always secures both trips, for **8 points**.

The best list chosen in advance contains Alex and one backup. Half the time they cover both trips. The other half they offer to do the same trip. The expected value is **6 points**. The two backups together can secure only one trip. Asking the fourth person leaves room for at most one trip plus the small errand. These alternatives exhaust the fixed pairs, and dropping a person from any pair cannot improve its score.

## Try a public case

Run from a source checkout with Python 3.10 or newer.

~~~python
from fractions import Fraction
from familycoordbench.joint.cards import card
from familycoordbench.joint.planner import Planner

planner = Planner(card(1008, limit=2, value=4))
assert planner.expected() == Fraction(25, 4)
assert planner.expected("fixed") == 6
first = planner.act({})
print(first)
~~~

To take the next step, call `planner.act(replies, policy)` with the answers received so far. The keys are member IDs. Each value lists all accepted offer IDs in the person's reply, including an empty list for a decline. Omit anyone who has not replied. Each call returns one action, either `{"op":"ask","who":"m1"}` or a final selection such as `{"op":"finish","offers":["p01"]}`. The caller supplies the next answer. A planner can be reused across branches in any order.

| Policy | How it chooses contacts |
| --- | --- |
| `adaptive` | Compare stopping with every possible next contact, taking all later decisions into account. |
| `fixed` | Before any replies, compare all contact sets up to the limit. Ask the entire chosen set in roster order. The final bookings still depend on the answers. |
| `greedy` | Choose the person with the largest immediate expected increase, as if booking right after their reply. Stop if nobody can increase the weight in one step. |
| `roster` | Follow the card's member order. Stop early when continuing along that order within the remaining limit cannot improve the score. |
| `available` | Follow descending probability of a nonempty reply, breaking ties in roster order. Use the same stopping rule as `roster`. |

All policies use the same final assignment solver. For strategies with a choice, equal expected weights favor fewer expected contacts, then lower expected total fees, then card order. Greedy makes this comparison over its one-step horizon. A finish action breaks assignment ties by fee and then the lexicographic order of selected positions in the offer list. The score itself contains only request weights.

## Why the optimum is exact

A booking can skip a job or use one of its at most six offers. Enumerating all three jobs gives at most 343 assignments, including the empty plan. Discard assignments over budget, assignments to the job's own requester, and overlapping intervals for a person or a shared resource. Time intervals include the start and exclude the end. The resource `none` can be used concurrently. Keep the best remaining assignment whose every offer was accepted by a contacted person.

The contact decision needs only the set of people already asked and the union of their confirmed offers. Each offer belongs to exactly one person. Because the four answers are independent, the order of earlier replies adds no information about anyone else. Each person is unasked or has given one of two replies, so at most 81 distinct states need consideration.

With no contacts left, finishing is the only legal decision. With contacts left, any policy must either finish or ask one of the remaining people. For each possible question, the optimal continuation has the average value of its two optimal child states. Comparing all these values with finishing gives the optimum by induction on the remaining contact count. The implementation adds integer totals over the remaining answer combinations. Stopping after asking `k` people contributes the same outcome to all `2 ** (4 - k)` completions. Dividing the root total by 16 gives an exact `Fraction`. This also weights branches correctly when contact counts differ.

## Reading the bounds

`expected(policy)` measures the policy before observing any replies. For each card the adaptive expectation bounds every policy subject to the same information and contact budget. A particular realized branch can favor another policy. Counting wins on individual branches answers a different question.

`best(replies)` returns a pair containing the maximum weight and selected offer IDs. It accepts up to four replies for diagnosis. Providing all four gives a full-information booking ceiling, which relaxes the contact budget. Use those replies only after the policy has acted. The gain from adapting the next question is the difference between adaptive and fixed expectations at the **same** contact limit.

The 16 combinations exhaust this synthetic answer model. They share a household, requests and constraints. Treat them together when comparing households. The results depend on the assumed reply probabilities, the household's stated weights and the available proposals. They measure booking decisions and make no claim about completed physical work.

Run `python -B -m unittest tests.test_joint_planner -v` to check the hand calculations, occupied minutes, card-order ties, contact limits and all answer combinations on small and public examples.
