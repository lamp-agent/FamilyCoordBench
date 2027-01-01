# Check a holdout before freezing it

[中文](holdout-review.zh-CN.md)

Can two readers see all three possibilities in the brief? Does each instruction then leave exactly one defensible choice? This optional review checks both questions before the [administrator freezes the source](holdout.md#2-freeze-the-material-before-evaluation). It does not score an assistant or change the evaluation protocol.

## Practice with two fictional households

From the source directory, use Python 3.10 or later and fresh paths. The two sample households and their answers are public. Every practice page and report carries the rehearsal label.

~~~sh
python -B -m study.holdout rehearsal --out runs/reading/source.json
python -B -m study.holdout_review start runs/reading/source.json runs/reading/round
~~~

Record the printed review digest separately. It binds the source and the randomization for this review. Keep the entire round with the administrator. Give each reader **only their own HTML file** from the current folder. Each page opens locally in a browser with JavaScript enabled.

1. Open `send/brief/` inside the round. Give the file starting with `A-` to one reader and the file starting with `B-` to the other. Keep the same assignments throughout.
2. Ask readers to work separately, mark every plausible option on each card and use **None** when no option fits. Ask them to rely only on the current card. Each reader clicks **Save answers** and returns one JSON file. There is no automatic upload. Closing a page before saving loses the selections.
3. Put both downloads in the round's `inbox/` under their original filenames. Keep earlier returns there. Substitute the recorded digest for `REVIEW_DIGEST` and run the command below.

~~~sh
python -B -m study.holdout_review advance runs/reading/source.json runs/reading/round --review REVIEW_DIGEST
~~~

The second stage has three deliveries. Repeat the same collection and `advance` command after **each** delivery.

| Both returns collected from | What the command produces |
| --- | --- |
| `send/brief/` | `send/detail-1/` |
| `send/detail-1/` | `send/detail-2/` |
| `send/detail-2/` | `send/detail-3/` |
| `send/detail-3/` | `admin/report.json` |

Each delivery presents one instruction per household. The number identifies the delivery. It has no fixed relationship to the instruction or correct choice. Each reader gets a separate shuffle of instructions, cards and options. The next pair of pages binds both earlier returns. A changed return will fail replay. Readers can still remember earlier cards, so keep the answer pattern and any feedback private until the review ends.

For practice, deliberately mark **None** for a brief on one page and all three choices on the other. The report should flag that brief for disagreement. The sample has two briefs and six detailed cases, each read twice.

## Check the private report

~~~sh
python -B -m study.holdout_review verify runs/reading/source.json runs/reading/round --review REVIEW_DIGEST
~~~

Verification reconstructs the pages and report from the source and eight returns. Exit 0 means the step succeeded with no flags reported. Exit 1 means the completed review contains cases to inspect, including when verification reproduces them. Exit 2 means an input is missing, invalid or changed, or an output could not be created.

Only the administrator should see `admin/`, `inbox/` and the source. The private report lists each group and variant in **source order starting at 1**. A null variant denotes the brief. The `A`, `B` and `expected` lists use **source choice indices starting at 0**. A reader's displayed order can differ on every page.

| Flag | What to inspect |
| --- | --- |
| `disagreement` | The two readers selected different sets |
| `A_none` | Reader A found no plausible option |
| `A_brief_restricted` | The brief already ruled out at least one option for A |
| `A_multiple` | More than one option remained after A read the instruction |
| `A_key_excluded` | A selected some options but excluded the author's keyed choice |

The same flags apply to B. Two readers can agree on an ambiguous instruction or on a different answer from the key. Inspect `flagged_cases` alongside `disagreements`. Each counts a case once even when it has several flags.

## Use a new private source

Follow [the writing and overlap checks](holdout.md#1-write-and-check-new-groups). Replace the sample source and round paths in `start`, `advance` and `verify` with restricted paths such as `study-private/source.json` and `study-private/reading-01`. Use fictional material. Keep names, answer hints and references to option positions out of the displayed text. Arrange voluntary participation, handling of returns and deletion with the readers in advance.

Resolve flagged cases and document the reasons privately. **Any source edit, including an answer key change, requires a fresh review directory and digest.** Do a final verification before freezing. After freezing, compare `source_sha256` in the review report with `private_sha256` in the frozen round's `admin/overlap.json`. A mismatch means the frozen material differs from the reviewed material.

## Bind a reviewed round

For a complete review with no flagged cases, the following optional freeze replays both readers' four deliveries before creating the ordinary [forms and commitment](holdout.md#2-freeze-the-material-before-evaluation). Use the original `REVIEW_DIGEST`. Save the printed freeze commitment and reviewed receipt SHA-256 separately, then use them for `COMMITMENT` and `RECEIPT_SHA`.

~~~sh
python -B -m study.reviewed_holdout freeze study-private/source.json study-private/reading-01 --review REVIEW_DIGEST --expect-mode private --out study-private/round
python -B -m study.reviewed_holdout verify study-private/source.json study-private/reading-01 study-private/round --review REVIEW_DIGEST --expect-mode private --commit COMMITMENT --receipt-sha256 RECEIPT_SHA
~~~

For an [earlier-round screen](holdout.md#check-earlier-rounds-you-administer), add the same `--prior DIRECTORY PIN` arguments to **both** commands. A match or flagged case stops the freeze with exit 1. Invalid input, missing returns or changes to a saved receipt stop verification with exit 2. Without earlier rounds the receipt records zero checked. To practice, use the rehearsal paths and `--expect-mode rehearsal` on both commands. A deliberately flagged rehearsal needs a fresh, unflagged review to complete this step.

The administrator keeps `admin/reviewed.json` and any `admin/history.json` alongside the private key. They bind the protocol, release, review, final report and earlier-round check to the commitment. The evaluation still uses only the original commitment. Verification needs the original files and the same earlier rounds. Complete it within the agreed retention period.

The organizer must establish that the readers were distinct, independent and unfamiliar with the keys. The files cannot verify participation, independence or the order in which people read the pages. Keep a separate record of those arrangements. Review originality, prior rounds and reasoning mechanisms separately.
