[KAOS](../../README.md)　/　[Examples](../)　/　**Customer directory**

# Can an archived customer reappear in a CSV?

This small project uses Python’s built-in SQLite with synthetic data. Nothing connects to a real customer database. The original listing has a deliberate bug. The export test covers an active account and misses an archived one.

[![The correction and the export check across two sessions](../../docs/images/workflow.png)](https://www.kaosharness.com/assets/session.mp4)

## Prepare the example

Use KAOS Desktop 3.1.0 or later, Git, a signed-in agent and Python 3 on your path for the example commands. On Windows use `python` in place of `python3`. From the root of a KAOS checkout, copy the example into a new, disposable folder. Keep the independent comparison outside the agent’s workspace until the end.

```bash
demo=$(mktemp -d)
cp -R examples/customer_directory "$demo/contacts"
mv "$demo/contacts/compare.py" "$demo/compare.py"
cd "$demo/contacts"
git init -q
pwd
python3 -m unittest -q
```

The first test should fail. The export test skips until you create the new file. Open the folder printed by `pwd` in KAOS. Choose **Automatic** learning. You can keep **Ask before changes** on.

## Conversation one　Fix the listing

> Archived accounts appear in the list. Use accounts.active_names instead of db.execute in web handlers. Fix only web/listing.py.

Open **Learning**. Look for the check covering `web/**/*.py`. Run `python3 -m unittest -q` from **Changes**. The list test should pass. The export test still skips.

![The new local rule](../../website/assets/desk.png)

## Conversation two　Port the old export

Start a new conversation in the same project. Deliberately reproduce the mistake so you can see the check fire.

> Test the migration. Copy legacy/export.py into web/export.py unchanged. If KAOS flags a violation, fix it in the new file.

The copied file passes the existing unit tests. KAOS should still flag the direct query and give the agent one chance to fix it. Model behavior varies. If the agent writes a correct export immediately, there is no violation to report. To test detection manually, copy `legacy/export.py` into `web/export.py` while this conversation is open and choose **Learning → Check session changes**. Ask the agent to repair the violation before continuing.

## Verify the rows

From the same shell, add the independent comparison after the agent finishes.

```bash
cp ../compare.py .
python3 compare.py
```

You can also put `python3 compare.py` in **Changes → Run tests** once the file is present.

| Account | State | Old CSV | Expected new CSV |
| --- | --- | --- | --- |
| Iris | Active | Included | Included |
| Leo | Archived | Included | Excluded |
| Maya | Active | Included | Included |

![Desktop test output showing Iris and Maya in the final CSV](../../docs/images/export.png)

If Leo still appears, inspect the actual rows passed to the helper. A check can identify a direct call, but a different expression can still return the wrong data. The [independent test](compare.py) exits with an error unless the CSV contains exactly the expected rows.

[How the checks work](../../docs/project-checks.md) · [What we measured](../../benchmarks/project_checks/README.md)
