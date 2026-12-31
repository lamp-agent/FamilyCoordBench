# Checking the value of asking a second person

Three errands compete for a household's money, time and equipment. The assistant can ask only two or three of four people. Does picking the next person after hearing the first reply improve the best achievable outcome?

The [independent checker](../familycoordbench/joint/audit.py) needs one public card and the actions from all sixteen possible household states. Its only imports are from the Python standard library. It computes the points available to each kind of policy without calling the assistant, planner or simulator.

## Three ceilings

Each member has two equally likely sets of offers they would accept. The four selections are independent, so each of the sixteen states counts once.

| Ceiling | Who can be asked? | What can change after a reply? |
| --- | --- | --- |
| `fixed` | An ordered list agreed before any replies, within the contact limit | The final allocation |
| `adaptive` | Any unasked member within the limit | The next person, when to stop and the final allocation |
| `omniscient` | All four replies are available | The final allocation |

All three numbers are sums of points across sixteen states. Divide by 16 to obtain expected points per run. The all-replies ceiling relaxes the contact limit. Even an assistant that knows everyone’s answer in advance must still obey the budget and scheduling constraints.

For example, suppose an assistant may ask two people. Errands A and B each earn four points. The first volunteer can do exactly one of them, with equal probability. The next two volunteers each cover a different one of those errands with probability one half. A fourth volunteer always accepts errand C for one point. Each errand costs ten, the budget is thirty, and there is no shared equipment conflict.

* A fixed list can secure five points by asking the first and fourth volunteers. Asking the first volunteer and one specialist also averages five points. The fixed ceiling is 80.
* After the first answer, the assistant can ask the specialist for the outstanding errand. This gives four points for certain and four more half the time. The adaptive ceiling is 96.
* With all replies available, errand C adds another point in each state. The all-replies ceiling is 112.

The [test fixture](../tests/test_joint_audit.py) includes this example and complete action records for both limited policies.

## How the calculation works

First the checker takes one offer or no offer for each errand, at most 343 combinations. A person cannot take their own errand. Intervals that meet at an endpoint are compatible. Overlapping assignments cannot use the same person or the same shared resource. The resource `none` never creates a conflict. Costs may add up to exactly the budget.

For each feasible allocation, the checker identifies its required volunteers and all states in which they accept those offers. This gives the best attainable score for each subset of asked members in each state. Stopping now is always permitted, including selecting nothing. For a given observed history, all compatible states agree on which allocations are possible using the replies already received.

The fixed ceiling maximizes the total over subsets within the limit. Question order cannot change a fixed subset's attainable score. For the adaptive ceiling, start with all sixteen states together. For each possible next person, group these states by that person's actual reply, solve each group separately and add the totals. Choose the best of these questions or stop. Two identical replies stay in the same group even when their hidden state bits differ.

## Check a card and a policy

Run this at the project root with Python 3.10 or later.

~~~python
from itertools import product
from familycoordbench.joint.audit import Certifier
from familycoordbench.joint.cards import card

audit = Certifier(card(1000, 2, 4))
assert audit.bounds() == {"adaptive": 128, "fixed": 128, "omniscient": 136}
rows = [
    dict(state=list(state), actions=[{"op": "finish", "offers": []}], points=0, fee=0)
    for state in product((0, 1), repeat=4)
]
assert audit.verify(rows) == 0
~~~

Each state contains four binary integers in the order of the card's `members`. Each row stores zero or more `{"op":"ask","who":"m0"}` actions and one final `{"op":"finish","offers":["p01"]}` action. The checker reconstructs answers from the card and state. Keep additional metadata outside the action objects.

`verify(rows)` returns the total for a legal deterministic policy. It rejects missing or duplicate states, repeated invitations, offers without the required confirmation, illegal allocations and inconsistent fees or points. Whenever two runs have the same ordered history of questions and visible replies, the next action must also match, including the choice to stop and the submitted offer order.

`verify(rows, policy="fixed")` also requires the same ordered list of people in every run and attainment of the fixed ceiling. `verify(rows, policy="adaptive")` requires attainment of the adaptive ceiling. A different optimal plan can pass the same checks. An invalid record raises `ValueError`. These checks establish that a deterministic policy could have generated the records. They cannot establish what information a process actually accessed.

Run the focused tests with `python -B -m unittest tests.test_joint_audit -v`.
