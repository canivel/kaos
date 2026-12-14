[Tutorials](README.md) / Desktop

# Send a reproducible bug report

A useful bug report gives another developer a way to reproduce the failure. Start with a small example and include the exact outcome you expected.

[![Send a reproducible bug report](../../website/assets/tutorials/report.webp)](https://www.kaosharness.com/learn/report)

**[Watch the narrated tutorial (0:34)](https://youtu.be/PYU2wTi6sEw?t=243)** · [Read online](https://www.kaosharness.com/guides/report) · [Reference guide](https://github.com/canivel/kaos/blob/main/docs/app.md) · [Issue forms](https://github.com/canivel/kaos/issues/new/choose)

## Before you start

Use Kaos 3.7.1 or later and a GitHub account. The example stops before submission.

## 1. Reproduce the issue

Try the smallest safe example that still fails. Note the operating system, the agent and the exact steps you took.

## 2. Open the draft

Choose Report a bug from Settings or beside a failed reply. Kaos opens a GitHub draft with your version filled in.

In Simple, open Updates. Kaos does not attach your conversation, log files or project files.

## 3. Confirm the build

Compare the version in the draft with the installed version. Describe what you expected and what happened instead.

Example title “A second scan counts the same ticket twice”. Include the input A17, B42, A17, expected two guests and actual three guests.

## 4. Remove sensitive details

Remove credentials, customer information and private paths. Review any screenshots before submitting the issue on GitHub.

Search existing issues first. For a proposal, choose the feature request form instead.

```
[Bug]  A second scan counts a guest twice
```

## Check your result

After submission, save the public issue URL. You can also open the issue chooser directly from the resources below.

Review any logs or screenshots for private paths, tokens and customer data before you submit the GitHub form.
