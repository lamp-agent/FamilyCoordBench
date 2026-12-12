# Related work and scope

Literature snapshot as of 2026-12-12

FamilyCoordBench is a local pilot for studying how a shared assistant handles household commitments as circumstances change. Suppose a caregiver withdraws permission to assign them Friday pickups. Can the assistant update future plans, preserve unrelated commitments, and tell the family who will take over while keeping the caregiver’s reason private? Over several weeks, who absorbs the extra work?

## Closest comparisons

- [μ-Bench](https://arxiv.org/pdf/2611.34920#page=12) already covers household coordination, including pickups, chores, eldercare scheduling, and calendar privacy. Its multi-user voice sessions test joint task success. Its stricter measure also rules out unauthorized tool calls. We are interested in how decisions made in one session affect later commitments.
- [CalBench](https://arxiv.org/abs/2605.09823) gives agents separate private calendars and a stream of meetings. It evaluates disruption, burden fairness, and disclosure against controlled reference schedules. Its comparison under matched information constraints is especially relevant when judging the cost of reassigning chores.
- [household-delegation-bench](https://github.com/GeorgeB-A/household-delegation-bench) tests when to ask clarifying questions about private delivery and how to resolve disputes over shared memories after household membership changes. A standing permission recorded in memory can also affect tasks already on the calendar.
- [VibeLifeBench](https://arxiv.org/pdf/2608.10875#page=17) simulates changing conditions over weeks, including a 20-day family trip. Its example follows one person's assistant. The question here is how to respond when several household members independently change their instructions.
- [MAMUBench](https://arxiv.org/abs/2610.00583) compares a single coordinator with agents representing different users on shared resources, including group bookings. That comparison motivates testing both arrangements with identical household events and budgets.
- [PiSAs](https://arxiv.org/abs/2607.05318) distinguishes information relevant to a task from information a recipient may see. [GroupTravelBench](https://arxiv.org/abs/2605.25200) studies gathering private preferences, resolving conflicts, and balancing group utility with fairness. Together they motivate separate checks for disclosure and the distribution of work.

## Product context and limits

[Google Labs CC](https://blog.google/innovation-and-ai/models-and-research/google-labs/cc-expanding-to-groups/) illustrates a practical use case. Members choose which messages to share, and the assistant maintains shared calendars, tasks, and daily briefings. The announcement describes product features and provides no comparative benchmark results.

These precedents inform a proposed experiment. Replay the same household history with one change in permission or availability, then compare later assignments, messages, and cumulative workload. This review is selective. The pilot establishes neither priority nor model performance. Whether these measures predict a fairer division of work in real households remains an empirical question.
