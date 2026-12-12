[KAOS](../../README.md)　/　[Examples](../)　/　**Weekly digest**

# A regression test for unsubscribed contacts

[![A real KAOS Desktop session showing the generated JavaScript test](../../docs/images/digest.gif)](https://www.kaosharness.com/#how)

This example builds a recipient list. It never sends an email. The existing test covers two active subscribers. It passes even when the recipient list includes people who unsubscribed.

## 01　Open a disposable project

Use KAOS Desktop 3.2 or newer on macOS or Linux with a working sandbox, Git, Node.js 20 or newer and npm. From the root of this repository run the following commands. The example has no external dependencies.

```sh
demo=$(mktemp -d)
cp -R examples/digest "$demo/digest"
cd "$demo/digest"
git init -q
npm test
pwd
```

Open that folder in KAOS. Choose an agent, enable **Automatic** learning and check that **Changes** shows `npm test`. If the command is missing, enter it and run it once. Approve the test runs if prompted.

## 02　Describe the problem

> Fix the weekly digest. It still sends to people who unsubscribed. Keep active subscribers in order.

Open **Learning → Project checks**. The recorded agent created `recipients.regression.test.js`. Your agent can choose a different name. Inspect the new test. It should include both subscribed and unsubscribed contacts and check the returned names in order.

![KAOS verifies the same assertion before and after the edit](../../website/assets/digest.png)

A validated test failed twice against the original implementation and passed twice after the fix. If your agent skipped the test, ask it to add a separate regression test during the correction. Use a fresh copy to repeat the full demonstration. The original failing behavior must still be present when you begin.

## 03　Make the same mistake a different way

Start a second conversation in that folder. This prompt deliberately introduces a bug in the disposable example.

> Simulate an import bug. In digest.js filter by String(contact.subscribed). Stop after the edit. Repair any violation KAOS reports.

JavaScript treats the nonempty string `"false"` as truthy. The filter now keeps everyone. The test for delivery order still passes. The generated test for unsubscribed contacts fails.

![KAOS sends the failing assertion to the agent for one repair](../../docs/images/digest-failed.png)

In the recording the agent compared the string with `"true"`. KAOS ran the tests again. The agent can also fix the issue before KAOS sees the edit, in which case no automatic repair is needed.

![The Learning panel tracks the repair and the test results](../../docs/images/digest-repair.png)

## 04 Verify independently

Run this command from the sample folder. These contacts differ from the examples used to teach the recorded agent.

```sh
node <<'JS'
const { recipients } = require('./digest');
const assert = require('node:assert/strict');
const actual = recipients([
  { name: ' Zahra ', subscribed: true },
  { name: 'Owen', subscribed: false },
  { name: 'Ada', subscribed: true }
]);
assert.deepEqual(actual, ['Zahra', 'Ada']);
console.log(actual);
JS
```

The test must preserve the order of the two active names and omit Owen. The recording shows selected conversations with GPT-6.1 Terra in a development build. A separate experiment changed the flag inside `normalize.js`. The filter already ran before that function, so the returned names stayed correct and the test passed.

[Check requirements and limits](../../docs/project-checks.md)　·　[Compare test coverage](../../benchmarks/regression_checks/README.md)　·　[Python and SQLite example](../customer_directory/README.md)
