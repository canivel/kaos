# Test a requirement before applying a build

In Kaos 4.0 the planner can propose small input and output examples during its existing planning call. The coordinator runs them on the combined patch in a separate offline copy. The model can misunderstand a requirement. Review the examples when the proposed answer looks wrong.

## Reuse a project assertion

In Kaos 4.1, imagine an upload retries the same three bytes. Your independent acceptance test already states the expected behavior.

```python
from resume import advance
assert advance(3, 3) == 3
```

Ask Factory to fix the upload position. If the planner provides no proven example, Kaos can use this assertion. It checks that the same wrong value appears twice on the original code, then checks the corrected result twice in disposable offline copies. A crash, denied command or changed test cannot qualify as evidence.

Look under **Verification** for the test file. At review time nothing has been saved. **Apply** saves qualified examples in the project. In **Review first**, approve them in Learning before they can block a later change. **Off** skips this step. A later build can use another model and omit the original acceptance command. The active check still runs, and a return to six bytes fails verification.

The fallback reads up to three short literal assertions in a direct Python or JavaScript acceptance script. It requires an unambiguous import of a changed file. It preserves nested tuple inputs in Python. Dynamic fixtures, unsupported return types and ambiguous imports stay in the original test suite. Keep the full suite enabled.

### When a prediction disagrees

In a project conversation with business review, Kaos may request one more prediction for a single changed file. An independent assertion on the same function must first fail twice on the original code and pass twice after the fix. Kaos checks that the disputed call also gives stable results before and after the change.

The selected model sees the request and the disputed inputs in a fresh conversation. Kaos withholds the patch and the two answers. Agreement with the patch sends the conflict to **manual review**. Compare both results in **Verification**. The disputed example cannot become a saved check, trigger automatic application or authorize deployment. Disagreement, a budget limit or an inconclusive response leaves the build blocked. A passing project test only covers the behavior it exercises.

## Check a chain of functions

Suppose a display labels light readings. The sensor sends a string. A reading of exactly 100 belongs in the high range. Three helpers pass their tests, but the display could subtract one before it calls the last helper.

Open the [sample contracts and project tests](../benchmarks/factory/products/linked_contracts.py). In a trusted project with the four modules, put these signatures in README.md.

~~~text
trimmed.py: trimmed(raw) Remove surrounding whitespace from a decimal string.
level.py: level(s) Convert a decimal string to an integer and clamp to 0..255.
zone.py: zone(n) Return 'low' if n < 100 and 'high' otherwise.
display.py: display(raw) Return zone(level(trimmed(raw))).
~~~

Use literal assertions in a separate acceptance script such as owner.py.

~~~python
from trimmed import trimmed
from level import level
from zone import zone

assert trimmed(" 100 ") == "100"
assert level("100") == 100
assert zone(100) == "high"
~~~

1. Open **Factory → Advanced**. Choose your project check and set the final acceptance command to **python3 -B owner.py**.
2. Ask Kaos to implement the contracts in README.md. Select **Suggest plan** and open the assignment for display.py.
3. Check the proposed example. The output from each assertion matches the next function’s input, so Kaos can derive that calling display with the original padded string must return **high**.
4. Run the build. If the display returns **low**, inspect the integrated result. With retries enabled, Kaos can send the input to the responsible worker and run the checks again.

The same process works for branches such as **gap(upper(xs), lower(xs))**. Both branches must agree on the same list. An assertion for one list cannot fill an evidence gap for another. The planner only joins explicit named calls and exact values from eligible project tests. It never runs the expression in the README. Missing evidence leaves a gap. Other model predictions can still appear in the plan.

For a documented sequence of state transitions, Kaos can join up to four steps when the result of each step exactly matches the starting state of the next. The planner keeps at most three examples per assignment. Python and JavaScript support this automatic derivation. Use project tests for other languages or requirements outside the supported forms.

## Build two files from a short specification

Suppose an import job needs to convert raw measurements and display a total. In a trusted project, create two empty files and put the following requirements in `requirements.md`.

```text
Keep input records unchanged.
units.py: scale(rows) doubles the second value of each [name, value] record. Return a list of lists in input order.
display.py: render(rows) calls scale and returns the sum of the doubled values as a string.
```

Add two short tests. In `verify.py`, write `import units, display` to check that both modules load. In `owner.py`, write the following.

```python
from display import render

assert render([["a", 2], ["b", 3]]) == "10"
```

Give Factory the goal “Follow requirements.md. Verify with python3 -B verify.py. Check the combined result with python3 -B owner.py.” In Advanced, confirm that the project command runs `verify.py` and the acceptance command runs `owner.py`. Include independent tests for the intermediate results as well.

For a native worker assigned one empty or comment-only file, Kaos can draft the whole file from a short specification. It includes project-wide rules, the matching interface and the code it depends on. A simple literal assertion from a readable project test may appear in the worker’s input. Keep your independent evaluation cases outside the project if you need a blind test.

Kaos verifies the draft in a temporary copy. If the worker needs more context, it can return to the usual tool workflow. The combined change still has to pass the project checks, acceptance test and enabled examples before review. Select **Keep workers running after a verified single-file submission** to use full turns.

For `scale(rows)`, a call with two records needs `"args":[[["a",2],["b",3]]]`. The outer list contains one argument. Kaos can repair a missing wrapper in a planner proposal when the signature is clear and there are multiple records of the same kind. It leaves your own examples and saved checks unchanged.

### When to check an example yourself

For a calculation over a numeric series with several settings, supply a visible example with a list of numbers as the answer. The planner can then vary one argument at a time. For example, keep the same measurements and interval width while changing the starting time. Check that the expected counts include empty intervals.

The planner can point an example at the test script by mistake. Kaos can redirect that proposal to a uniquely documented export in the same assignment. If a generated example uses a list where the visible assertion uses a dictionary, or changes a consistently numeric record field to text, Kaos sets it aside as uncertain. Look for the count of examples set aside. A real API can accept several types. Add a deliberate example in Advanced to check an alternative format.

For a parser, the difference between `["B", "12"]` and `["B12"]` matters. Suppose your specification says `parser.mjs: export extract(text) returns maximal runs of letters or digits.` A letter followed by a digit still belongs to the same run. For simple ASCII character classes, Kaos can correct a proposed split when the characters and their order are already correct. The native plan records these changes in `example_audit.partition_repairs`. It leaves saved and manually entered examples alone. Add a separate test if your format has exceptions.

A Python tuple becomes a list in JSON. The result panel flags this conversion. If your API requires a list of lists, a Python test like the following checks both the values and the containers.

```python
from units import scale

rows = scale([["a", 2], ["b", 3]])
assert rows == [["a", 4], ["b", 6]]
assert scale([]) == []
```

## Derive a new check from a project test

Suppose the billing screen displays the distinct regions covered by a contract. A worker could return the input unchanged and still pass a test that uses two sorted regions. Start with a trusted project that contains `regions.py`. Add this line to `requirements.md`.

```text
regions.py: regions(items) returns sorted unique region codes. Input order does not matter. Duplicate entries do not affect the result.
```

In `owner.py`, write a direct assertion.

```python
from regions import regions

assert regions(["CA", "NY"]) == ["CA", "NY"]
```

Choose **Advanced**. Set the acceptance command to `python3 -B owner.py`. Ask a native model to “Follow requirements.md. Implement regions.” Choose **Suggest plan** and check the proposed calls.

| Input | Expected result | What it checks |
| --- | --- | --- |
| `["CA", "NY"]` | `["CA", "NY"]` | Existing project assertion |
| `["NY", "CA"]` | `["CA", "NY"]` | Input order |
| `["CA", "CA", "NY"]` | `["CA", "NY"]` | Duplicate entries |

Kaos takes the expected result from the existing assertion. It needs no additional model call. Returning the input unchanged fails both new cases.

This works for a directly imported, uniquely assigned function with one list argument. Put the function and the exact sentences above on the same interface line. You can also write “Input order does not affect the result.” Each assignment has room for three examples. A supported rule can fill free slots or correct an unconfirmed prediction for the same input. The count appears in `example_audit.derived`. Project assertions and saved checks stay unchanged.

When the planner suggests more than three examples for one assignment, Kaos shares the available slots across functions. It gives new inputs priority over calls already covered by a project assertion. If records share a key and differ in one field, Kaos can prioritize that case to exercise tie handling. You can edit the proposed calls before running them.

For other requirements the planner can suggest cases for individual functions, such as equal scores, a numeric threshold or a repeated key. Those answers still need checking. When a proposed list of records is wrapped in an extra list, Kaos can remove one layer if multiple parameters or project assertions confirm the layout. Check `example_audit.record_repairs` for the count.

### Catch an off-by-one error before review

A check for 25 passes whether a cutoff is inclusive or exclusive. To test the cutoff itself, use the same setup with a file named `limit.py` and this requirement in `requirements.md`.

```text
limit.py: ok(x) accepts integers. Return x >= 10.
```

Add the following to `owner.py`.

```python
from limit import ok
assert ok(25) == True
```

Ask Factory to follow the requirements and implement `ok`. With space for three examples, the plan checks that 10 passes, 9 fails and 11 passes. A worker that implements `x > 10` passes the original test but fails at 10. Factory checks the rule and project assertion again before blocking that patch. An incorrect planner prediction for 10 can be corrected without asking you to decide.

Use an unconditional comparison on a single integer argument and a literal integer cutoff. Kaos supports `<`, `<=`, `>`, `>=`, `==` and `!=`. A second condition, a restricted domain or a contradictory project test prevents this inference.

For a function that normalizes data, an explicit sentence such as “This function is idempotent.” means that normalizing the result again must leave it unchanged. For a reversible transformation that undoes itself, “Applying it twice restores the input.” lets Factory check the reverse direction from a single assertion. Put the sentence on the same line as the function signature. These rules apply to native plans for Python and JavaScript. Keep the original acceptance test in place.

### Turn a requirement into a check

Say you have a tax service that answers a batch of queries. The existing test sends two prices in ascending order. A worker could sort the inputs and forget to restore their order. That test would pass.

Put the following sentence in `requirements.md`.

```text
tax.py: taxes(prices) Each price is an independent query. Return one answer per query in the same order. The tax is ten percent. All prices are multiples of ten.
```

Use this project test in `owner.py`.

```python
from tax import taxes
assert taxes([20, 70]) == [2, 7]
```

In Software Factory, choose **Advanced** and ask it to follow `requirements.md`. Select `python3 -B owner.py` as the final acceptance test and choose **Suggest plan**. Check the examples for `taxes([70, 20]) == [7, 2]`. Kaos can infer this by reversing the prices and their corresponding results. It needs no additional model call or knowledge of how tax is calculated.

The native Python and JavaScript planner also recognizes some running calculations, explicit cutoffs, tie rules and limits that allow zero. An existing assertion must agree with the proposed rule. For a single unary function, a short standalone instruction such as “Return true when the value is at least 10.” can use the function imported by the project test. Use explicit file and function signatures if several functions are involved.

Kaos can set aside an impossible model prediction, for example when a documented pairwise sum would lose part of the total. A discarded prediction adds no coverage. The original project test, saved checks and manually entered examples still apply.

If **Retry once** is on, Kaos can retry the responsible worker when it reconstructs a failed check from the requirement and original project test. The worker sees the failing input and a short explanation. The coordinator keeps the expected result and checks the combined change again. The retry uses the remaining budget. If a prediction has no independent support, inspect the evidence before deciding whether to accept it.

The supported language is limited. If queries depend on earlier requests or a tie rule has exceptions, add an explicit acceptance test. Always inspect the plan for the examples that actually fit.

### Check a sequence and its summary

Consider a battery meter with capacity five. If a reading goes below zero, the next update starts at zero. A program that only clips the displayed number can look right until the next charge.

Put both interfaces in `requirements.md`.

```text
levels.py: levels(changes) Start at 3. Add signed changes in order. Clamp to [0, 5] after each step. Return the level after each step.
drops.py: drops(changes) Uses levels. Count decreases between successive readings.
```

Create `owner.py` with an assertion you trust.

```python
from levels import levels
assert levels([1, -2]) == [4, 2]
```

Ask Factory to implement both interfaces in `requirements.md`. Set the independent acceptance command to `python3 -B owner.py` and choose **Suggest plan**. Inspect the examples in the plan.

- A withdrawal of four followed by a charge of one should leave one unit. The sequence `[-4, 1, -1, 3]` should produce `[0, 1, 0, 3]`. A program that retains a negative balance reports zero on the second step.
- The two readings in the project assertion go from four to two. That means `drops([1, -2])` must return one. Kaos can check this second function before running any worker code.

Kaos checks the transition rule against the project's examples. It can also check explicit rolling window sizes, queue order, cumulative totals, repeat visits and some numerical summaries. For a stated per-key limit, Kaos can test another request after a project example has exhausted that key. A planner's guess never supplies a new expected value. If the project omits the event order or has exceptions, write a direct assertion for the case that matters.

When you inspect a native plan, `example_audit.corrected` counts proposed answers that independent evidence corrected. `example_audit.inconsistent_pairs` counts dependent guesses set aside when the planner predicted incompatible results for the same input. The helper prediction remains a separate check. These counts describe planning only. Read `example_results` to see what ran. The number of free slots and the project evidence determine which checks fit.

### Check what happens after a second event

A shopping cart starts with two items. Remove five, then add one. The cart should contain one item. An implementation that adds the changes together and clamps only at the end returns zero.

Put these two lines in your project requirements.

```text
cart.py: change(count,delta) adds delta to count with a minimum of zero.
batch.py: apply(count,deltas) applies change(count,delta) to each delta in deltas in order. Return the final state.
```

Include these assertions in the acceptance test.

```python
from cart import change
assert change(2, -5) == 0
assert change(0, 1) == 1
```

Choose **Suggest plan**. Look for `apply(2, [-5, 1]) == 1` in the examples. Kaos connects the first result to the second input. It can compute the answer before a worker writes the batch code.

Two more relationships work in the native Python and JavaScript planner.

- **Competing rows.** Write `shipping.py: pick(rows) takes [name,price] pairs. Return the name of the first row with the lowest price.` Include a direct assertion such as `assert pick([["A", 8], ["B", 6]]) == "B"`. Kaos can tie the prices and reverse the rows. The winner must change with the order.
- **Multiple functions.** Write `reader.py: read(raw) returns parse(trim(raw)).` Document the helpers on their own interface lines and import them directly in the test. Given `trim(" 7 ") == "7"` and `parse("7") == 7`, Kaos can check `read(" 7 ") == 7`.

Use these forms when the rule always applies. Kaos skips ambiguous links, conflicting results and unsupported wording. A plan has three example slots per assignment. If the plan repeats a project test, Kaos can reuse that slot for another input to the same function. When reversing a tie changes the winner, it tries to keep both orders together. Check the actual examples to see which inputs it covered. The CLI and MCP plan expose the number added or corrected in `example_audit.derived`. For ordinary prose, the planner may suggest inputs. It still has to predict the answers.

### When a proposed answer conflicts with the project

The planner can propose a call with a missing argument. Kaos checks the named signature against the project test. For a function that takes a single list, an empty argument list can mean the planner missed the outer wrapper. If the signature and project example agree, Kaos passes an empty list. It sets aside other calls with an unsupported argument count. It leaves optional and ambiguous signatures alone.

For a result made of rows, declare the columns and their order. For example, write “Return [name,score] pairs. Order by score descending then ASCII name ascending.” Include a project assertion with two different scores in that order. Kaos can reorder a model prediction without changing the values. For a rule like “Return only groups containing at least three items.” it can set aside an impossible prediction containing a group of two. The group size still needs a real test. Kaos cannot infer what belongs in the missing position.

These checks run during planning. The desktop plan shows the changes. CLI and MCP clients can read the counts in `example_audit.arity`, `example_audit.cardinality` and `example_audit.ordering` when present. A discarded example provides no coverage. User examples, saved checks and the project's own tests remain in force.

## Preserve current behavior

Suppose a refactor changes how your app divides search results into pages. Six results at three per page still produce two pages. Seven results now produce two pages as well. The last result disappears.

1. Open the working project before editing. Choose **Advanced** in Software Factory. Ask Kaos to refactor `pages(total,size)` in `pages.mjs` and preserve its behavior. Choose **Suggest plan**.
2. Expand **Acceptance examples → Preserve current behavior**. Inspect the original calls. **Nearby inputs** suggests small changes such as moving from six results to seven. The suggestions can be outside your function’s domain. Edit them before running. If the planner found no calls, enter a JSON list yourself.
3. Choose **Capture current behavior**. After you approve, Kaos runs the functions twice from one snapshot in separate offline copies. A crash, unstable answers or detected credentials prevent saving the set. Use trusted pure functions and synthetic data. A stable answer can still be a bug.
4. In project checks, confirm that the answer for seven results is three. Choose **Enable examples**. Capture stores a pending set and leaves the assignment editor unchanged. Clear any conflicting model prediction from that editor before starting the build.
5. Run the refactor. The enabled check runs on the combined changes, including when another model writes them. A later change to the intended behavior requires reviewing or retiring the saved set.

**Nearby inputs** can suggest up to three calls per assignment. For a small set of records, it can repeat a record, make two values equal or reverse the order. For a numeric series and a threshold, it can suggest an observed value or the gap between two samples. Inspect the proposed arguments. Reordering a series can violate a requirement for sorted inputs. Remove such cases before capture.

From a terminal, save the following as `../calls.json`.

```json
[{"file":"pages.mjs","call":"pages","args":[6,3]},
 {"file":"pages.mjs","call":"pages","args":[7,3]}]
```

```sh
kaos factory capture ../calls.json --cwd . --approve
kaos factory examples --cwd .
kaos factory examples --cwd . --enable RUN_ID
```

Use the ID printed by capture. It ignores any supplied expected answers. Capture is for an existing implementation you trust. A new feature needs requirements and tests that describe the intended change.

## Check what changes outside the return value

Ask Factory to “Sort the records by score. Do not mutate inputs.” Give it a Python or JavaScript function that accepts a collection. Include an example with records in reverse order. A function can return the right result and still reorder a list that the caller uses elsewhere.

Kaos compares the arguments just before and just after the call in the same offline test. It checks nested data too. Look for **Inputs unchanged** in Verification. If one worker owns the failing file and you enabled **Retry once**, that worker can correct the change within the existing budget. A changed input cannot be approved as a disputed prediction.

This check requires an explicit sentence in the build goal and an executable example. “Do not modify inputs.” and “Never change the input arrays.” also work. It detects differences visible after the call. It cannot detect a temporary write that the function reverses before returning. Keep the instruction out of tasks that intentionally change inputs.

When a saved example qualifies by failing repeatedly on the original code and passing on the patch, the input check stays with it. Review pending checks before enabling them. A later model runs the same enabled check without needing the original conversation. Retiring the example also retires its input check.

## Test whether your examples catch a regression

Suppose a shipping rate applies to orders of **at least two items**. One item costs the regular rate. A test for one item alone cannot distinguish `quantity >= 2` from `quantity > 2`.

In **Preserve current behavior**, enter a call with one item. Enable **Try nearby inputs** and choose **Capture current behavior**. The CLI equivalent is `kaos factory capture ../calls.json --cwd . --approve --strengthen`.

Kaos tries up to ten inputs and four temporary comparisons in offline copies. It checks for repeatable differences in returned values. A crash earns no credit. It keeps your original calls and fills any remaining slots with inputs that detect additional changes, then pairs with the same observed result. For this example, check the price at exactly two items. You can inspect the counts and transformations in `mutation_audit`.

If you provide two calls, Kaos alternates between them when it tries new inputs. It also alternates between files when changing comparisons. A function with many conditions can otherwise use every attempt. When two proposals catch the same number of additional changes, Kaos favors a stable result and a different transformation.

Only run this on trusted functions. Check that each suggested input is valid. For instance, a quantity of zero can give a repeatable result even if your app accepts only positive quantities. An unchanged result for two inputs says nothing about every other input. The set stays pending until you enable it. No model call is needed.

## Check a proposed answer

If a planner puts an extra list around a fixed set of values, Kaos can remove that layer before running the test. For example, a written interface might declare `limits [low,high]` and a project test might pass `[2,9]`. A generated `[[4,8]]` can then become `[4,8]`. This requires a matching parameter name, an unambiguous declaration and compatible literal values in the project test. Your own examples and saved answers stay unchanged.

The planner looks for a small example that would expose a plausible mistake. For an optimization task, the first valid answer might cost more than a later one. For a cyclic interval, test both sides of the wrap. These suggestions leave your verification commands unchanged.

A complete swap between single-file assignments can be corrected when each documented function has a unique target and the proposed file names and calls agree on the swap. Ambiguous ownership stays unchanged. The planner can set aside generated inputs outside an explicit integer range such as `levels(n) takes integers 1..5.` It preserves tests that request invalid-input handling and leaves hand-written and saved answers alone.

The native planner removes duplicate calls, respects enabled checks and checks simple function signatures locally. With no extra model call, **Simple** shows how many predictions still need confirmation. When an unchecked answer disagrees, review it before a retry. A qualifying set from that plan stays pending even in Automatic mode.

A generated answer can be **disputed** when an unchanged, separate project test passes and repeated checks give no independent support for the prediction. Kaos compares the original snapshot and the patch twice. A possible regression, a runtime error, an edited example or a saved rule still blocks the build. An unconfirmed prediction never earns learning credit. Review the example under **Verification**. To apply after review, confirm the prompt or use `kaos factory apply RUN_ID --approve --accept-disputes`. Otherwise leave the patch unapplied and edit the plan. Issue jobs and approved schedules cannot use this exception.

When the project test proves a fix on the same function, Kaos can check the prediction against a stated requirement. For example, a predicted index might point to an element the user explicitly excluded. Kaos checks that the requirement holds for the project examples and the revised output. Every disputed prediction must violate the same condition. **Verification** explains the conflict. This route needs no second model call. A person still has to review the patch and confirm the disagreement.

### Review outputs without guessing the answer

In **Simple**, ask for a change to an existing function. For example, “Trim extra spaces in preview labels. Change only label.py.” Keep a smoke test and a separate acceptance script in the project. Both should call the same function with different literal inputs. A Python assertion can include a list of tuples, such as a list of device names and readings. Kaos preserves the tuple shape when it tries new records.

For a supported small Python or JavaScript function, the planner proposes new arguments. Kaos runs those calls twice in isolated copies and checks for exceptions, input changes and inconsistent results. A project assertion or an enabled saved check can establish the expected value. If your requirement explicitly says that input order does not matter, Kaos can also use a known answer for the reversed list and compare both orders.

Suppose the project tests cover a label with one surrounding space. Kaos tries two spaces and displays the result in **Review outputs**. Read the input and the observed output together. Seeing the same result twice establishes repeatability. You still decide whether the label looks right when the project has no answer for it.

- If the result is right, review the business impact and choose **Apply**. Confirm the unverified outputs in the prompt.
- If the result is wrong, cancel. Follow up with the missing requirement or add a project assertion and run the build again.

Pending outputs prevent automatic application and Git delivery. Kaos never learns an observed output as an expected value. A separate project assertion can still qualify for learning. For requests with multiple targets, custom hooks or unsupported tests, Factory keeps the existing planning and review process.

### Check duplicates and tie order

Suppose a team tags incidents by service. You want to find the services involved in the most incidents. A repeated tag inside one incident counts once. When two services tie, the one seen first should appear first.

1. In **Simple**, open a project with an existing function and two separate tests. Include an example with a clear winner, such as `[["search", "cart"], ["cart"]]` returning `["cart"]`.
2. Ask “Fix labels.py. Each incident is a list of service names. Count each service once per incident. Return names tied for the highest count in order of first appearance. Change only labels.py.”
3. Open **Verification**. Kaos can use the project’s values to test duplicates, reverse the order of a tie and check whether multiple incidents outweigh a single repeated tag. On `[["search", "search", "cart"]]`, both services count once. The answer is `["search", "cart"]`.
4. In **Confirmed outputs**, look for **Calculated from requirement**. Kaos computed the answer separately and checked the patch twice. Your business review policy still determines who can apply the change.

This works for explicit rules covering first or last occurrence, most or least frequent values, one count per group and the longest continuous sequence with a repetition limit. The checks handle small lists of strings or integers. An exact answer requires matching project assertions and a verified change in behavior. Extra conditions, conflicting evidence or missing proof can still require review or stop the build. Generated values never become saved answers.

### Verify changes in state

Suppose you ask for an all-or-nothing debit. The request specifies nonnegative amounts, a zero balance for absent keys and no new accounts. Your project test debits an existing account. In **Simple**, Kaos can vary that example in a disposable copy.

- Add a zero debit for an absent account. The valid debit still succeeds and the absent account stays absent.
- Request more than that absent account holds. Every balance must stay the same.
- Follow the rejected transaction with a valid one. Only the valid debit counts.

A second check covers selecting a record before filtering by age. If the latest timestamp includes future observations, Kaos can pair an old record with a future one for the same key and try both orders. Neither should return the key as stale.

For a request to find the length of a shortest or longest nonempty contiguous window, Kaos can independently enumerate every interval on small inputs. For example, the shortest window with a sum of 7 in `[2, 5, 7]` has length 1. The first match has length 2. This check requires a literal condition on the sum, product, minimum or maximum and a matching project example. It skips ambiguous requirements, inputs longer than 24 integers and cases without a match. You still review any unconfirmed outputs.

For a function with a list and a threshold, specify both endpoints and what should happen when two windows have the same length. For example, “region(values, limit) Return [start, end] for the longest nonempty contiguous window with sum at most limit. Use zero-based inclusive indices and prefer the later start on ties. Return [] if none qualifies.” On `[7, -4]` with a limit of 3, the first value exceeds the limit but the entire window qualifies. Kaos checks each candidate on short inputs. It leaves ambiguous indexing or tie rules for review.

Look under **Verification → State check**. The worker can get feedback while editing. Factory repeats the check independently on the combined patch. An error or a wrong result stops the build. These checks require a compatible literal assertion in a separate Python or JavaScript acceptance script. If the rule is ambiguous, supply an explicit acceptance test. Kaos never adds these generated cases to your saved checks.

A placeholder can give a misleading result. Suppose it always returns an empty list and the planner also predicts an empty list for one input. Kaos can send that disagreement to review only if the original module contains a single constant-return function and a separate project assertion on that same function fails twice before the patch and passes twice after it. You still decide whether to apply the change. Kaos never saves the disputed answer as a check.

If a prediction concerns a helper, Kaos can repeat a project assertion with the same arguments on the calling function. It tries the patch twice, then restores just the helper file in a disposable copy and tries twice more. A consistent pass followed by a consistent wrong answer supports sending the disagreement to review. A crash, an unrelated import or a test on different inputs gives no such evidence.

Kaos also checks explicit return order when the result has the expected values in a different order. For example, a contract that says “Return coordinates [row,column] in row-major order.” lets it distinguish an ordering defect from a disputed prediction. A confirmed ordering defect still blocks the patch.

Advanced offers a second prediction with the same model. The reviewer gets the request, the requested short spec if available, and a batch of inputs. It receives no planner answers or worker patch. It can omit good cases or repeat a mistake. Enable it with the checkbox under **Assignments** or `kaos factory plan --review-examples`. It uses at most one extra call within the planning budget. If unavailable, proposals remain unchecked. [Compare the results](../benchmarks/factory/products/acceptance-results.md).

### Check isolation across dependent workers

Suppose one worker creates an editor buffer, two others implement typing and undo, and the last worker displays the result. A bug can make every editor share the same list. Opening the next editor clears that list. A test that finishes one session before starting the next can still pass.

In Kaos 4.1, include these requirements in your request when they apply.

> Sessions must remain isolated. Queries are read-only.

Set the project’s final acceptance test in **Factory → Advanced**. In this example, the project already has a Python script with two separate sessions.

```python
from buffer import start
from write import add
from remove import undo
from display import show

first = start()
add(first, "one")
add(first, "three")
undo(first)
assert show(first) == ["one"]

second = start()
add(second, "two")
assert show(second) == ["two"]
```

Once those tests pass, Kaos opens both sessions in an offline copy. It alternates their edits in order and checks each display against the project’s original answer. When you require read-only queries, Kaos also compares the state before and after each read. This catches a display that returns the right contents but clears the buffer. The extra check uses no model calls.

The review summary shows how many scenarios stayed isolated. If verification fails, open **Verification → State check** for the affected scenario and the files called by the test. The project stays unchanged. The CLI build summary and `harness_factory_show` include the same evidence in `state_checks`. The evidence omits input values and expected answers.

When a named update explicitly leaves state unchanged for a zero argument or equal endpoints, Kaos can repeat it under that condition. It checks that the same read still returns the original answer. For example, a deletion that requires a positive-length intersection cannot remove anything for an empty interval. Kaos only tries these extra calls for supported signatures and integer examples with read-only queries. It checks up to four calls per scenario. A failed probe blocks the build even when both project scripts passed.

The first version recognizes two to eight straight-line scenarios in an unchanged root-level Python acceptance script up to 16 KiB. Use direct imports, literal arguments, a fresh variable per instance, calls with the instance as the first argument and a final equality assertion. The checks need distinct cases and changed modules linked by worker dependencies. Read-only comparisons support bounded plain Python data. Dynamic setup, conditional requirements and unrelated assignments keep the usual checks. A missing isolation result means Kaos did not verify isolation. This replay checks a specific interleaving. Keep separate tests for parallel requests, database transactions and race conditions.

## Try one correction and a later refactor

In a disposable folder, save this as `resume.py`.

```python
def advance(current, received):
    return current + received
```

In Software Factory, open the folder in Simple and enter this request.

> Fix advance(current, received) in resume.py. These are positions in the same upload. Keep whichever position is larger. A duplicate acknowledgment must leave the position unchanged. An earlier acknowledgment must never move the position backward.

Kaos can plan and run checks with the build. For a repeatable exercise, use Advanced and choose **Suggest plan**. Expand **Acceptance examples** on the assignment. Check the proposed calls or paste these examples.

```json
[
  {"file":"resume.py","call":"advance","args":[3,3],"expect":3},
  {"file":"resume.py","call":"advance","args":[5,2],"expect":5},
  {"file":"resume.py","call":"advance","args":[2,7],"expect":7}
]
```

1. Review the project test command. Keep your own acceptance command if you have one. A working test suite remains required. In a new project Simple can ask a worker to supply a smoke test.
2. Run the build. Look under **Verification** for the file, function, inputs, expected answer and result. A missing export or a runtime error leaves the example unverified. A wrong return value fails the check.
3. If the expected answer is wrong, choose **Review examples** on the blocked local build. Edit the JSON and choose **Recheck saved changes**. Kaos checks the existing patch again without calling the model. This cannot remove an active saved rule. Linked issues and scheduled jobs need a new approved plan.
4. Apply only after reviewing the patch. With learning enabled, Kaos can save up to three new examples per build that reproducibly failed on the original implementation and passed on the combined change. It repeats the comparison, checking for stable output. A missing original function cannot establish a previous failure.
5. Open the same project, ask another model to refactor the function and leave the examples empty. An active saved check runs on the combined result. A real change to the requirement can justify retiring the old examples. Review or retire a set together in the project checks panel or with the CLI.

## Scope and limits

- The supported interface is a named, deterministic Python or JavaScript function with JSON arguments and a JSON-compatible return value. Use project-relative Python, JS, MJS or CJS files. Each assignment takes at most three distinct inputs within 4 KB of compact JSON. Use synthetic data. Run records and the local evidence store contain the examples.
- The runner checks for an offline sandbox and the required Python 3 or Node executable before starting workers. It obtains command permission at runtime. Examples cannot supply shell commands. The coordinator keeps expected answers outside the project and compares results itself. A targeted repair can receive the failing case if enabled. Avoid functions with side effects or console output.
- A planner can omit examples. Use an existing test command or [browser scenario](factory-38.md) for a service, user journey or unsupported language. The planner does not generate browser, simulator or model-quality tests automatically.
- A disagreement with a passing owner test requires review. A passing planner example alone cannot establish that all requirements were met. Automatic learning activates qualified examples after apply. Review mode holds them pending. Off still verifies new examples but skips saved ones and stores no new rules.
- For a short specification, explicitly ask Kaos to follow a document such as `Follow requirements.md`. The native planner and workers can use one requested project-root text document up to 1,500 bytes, subject to read permissions, hooks and credential filtering. Larger documents remain available through normal project tools. Simple charges planning against the same conversation limit as implementation.

## Terminal and MCP

The `examples` field belongs to each assignment in a [Factory plan](cli-reference.md#kaos-factory). Keep commands and approval outside the examples. For a failed local build, put one list per assignment in `revised.json`. For one worker the outer list contains one list of example objects.

```sh
kaos factory show RUN_ID --summary
kaos factory recheck RUN_ID --examples revised.json --approve
kaos factory examples --cwd .
kaos factory examples --cwd . --enable RUN_ID
kaos factory examples --cwd . --retire RUN_ID
```

The read-only MCP tool `harness_factory_show` includes `example_results` when available. It omits arguments, expected values and raw function output. [See how we evaluated the feature](../benchmarks/factory/products/outcome-results.md).

## Use an existing acceptance test while planning

In Advanced, select the final acceptance command before choosing **Suggest plan**. Simple uses the acceptance command it discovers in the project. From the terminal, pass the command to the planner.

~~~sh
kaos factory plan "Follow requirements.md. Preserve editor actions after restart." \
  --model local --verify "python3 -B smoke.py" \
  --acceptance "python3 -B owner.py" > ../editor-plan.json
~~~

Suppose the editor records an append as a single string. A test in the selected Python script might contain this line.

~~~python
assert buttons(["+a"]) == ["save", "undo"]
~~~

The native planner can see the function, the literal arguments and the expected answer from this project test. It can use that format to propose another case, such as checking that undo restores empty text and enables redo. Splitting the first action into `"+"` and `"a"` would test a different input.

Kaos reads up to two compact assertions from a single directly selected script of up to 4,096 bytes. It recognizes simple Python equality assertions, selected Node assertions and literal Node test snippets in Python. It skips unsupported expressions, restricted files, detected secrets and projects with hooks. The planner does not execute the test. The original command still runs independently on the combined build. A planner example that disagrees with a passing project test still requires review.

When a short named specification contains a unique `path: requirement` line matching the assignment's single file, Kaos highlights the exact wording for the worker. For an eligible verified submission, Kaos can also tell a worker that a file contains only comments or is empty and name completed prerequisite files. Both hints use local evidence. Neither requires a separate model call.


## Recover a missing import

A Python worker can use a module finished by a prerequisite worker. When a complete file refers to a sibling module without binding its name, Kaos can flag the missing import before accepting the file. The worker can submit a complete replacement or add the named import in the next edit. Kaos compares the Python syntax trees to confirm that only the import changed, then runs verification. Edits to the implementation still require the worker to finish its work. Project hooks, denied reads and the existing check policy continue to apply.

The [private two-module evaluation](../benchmarks/factory/products/module-results.md) separates submitted code, completed tasks, and generated test quality.
