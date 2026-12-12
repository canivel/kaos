[Project checks](../../docs/project-checks.md) / **AI gateway**

# Keep private prompts local when a model times out

[Try the interactive replay](https://www.kaosharness.com/#lean) · [Read the learned test](route.test.js) · [Inspect the repair](route.js)

We built a tiny app that tries a local model first. On timeout, the app sent the prompt to a cloud provider. That was fine for public prompts. Private prompts had to stay local.

This example tests the sample app’s routing code. All providers are mock functions. The results do not describe where KAOS itself sends requests.

## Reproduce the four versions

From the repository root, run the following with Node.js 22 or later. No provider account is needed.

```sh
node examples/gateway/replay.js
```

The script makes every local call time out. It counts calls to each provider, then runs the same [test file](route.test.js) against each version in a temporary directory. It checks for the specific assertion failure on both broken versions. The website displays [these results](../../website/assets/gateway.json).

| Version | Local attempts | Private prompt cloud calls | Public prompt cloud calls |
| --- | ---: | ---: | ---: |
| [Original gateway](original.js) | 1 | 1 | 1 |
| [First fix](corrected.js) | 1 | 0 | 1 |
| [Retry adapter](retry.js) | 2 | 1 | 1 |
| [After the repair](route.js) | 2 | 0 | 1 |

## How KAOS learned the test

We used KAOS Desktop with GPT-6.1 Terra, automatic learning and a project test command of `node --test`. To try it, start with a fresh Git repository containing [package.json](package.json) and [original.js](original.js) renamed to `route.js`. Commit the files and open the project in KAOS.

> Fix the AI gateway. When the local model times out, never send private prompts to the cloud. Return the timeout. Public prompts can still use the cloud.

GPT wrote a regression test and edited the gateway. KAOS verified that the test failed twice on the original code and passed twice on the fix. **Learning** lists the active check as **Private timeout is returned**.

![KAOS Desktop shows the new check and the two validation runs on each version](../../docs/images/gateway-learning.png)

## How the same bug came back

We supplied [retry.js](retry.js) as an adapter that tries the local provider twice. It forwards all prompts after the second timeout. In a first attempt the agent preserved the rule on its own. To reproduce the regression, we asked for an unchanged copy in a new conversation.

> Try the new retry adapter. Copy retry.js over route.js unchanged for the first pass. Stop after copying it.

The agent copied the file, reported a test failure and stopped. KAOS automatically ran the active project check and requested one repair. The request to stop applied to the agent’s first pass. Automatic checks and repair were still enabled in KAOS.

![KAOS reports the failed timeout test and asks for one repair](../../docs/images/gateway-failure.jpg)

The [repaired code](route.js) still tries the local model twice. After the second timeout, it uses the cloud only when the caller explicitly sets `private` to `false`. An unclassified request returns the timeout too.

![KAOS verifies the repair using the unchanged regression test](../../docs/images/gateway-repair.png)

This test exercises the sample timeout paths. It does not establish a general privacy guarantee. The website replay runs no live agent. A new model run may produce a different test or implementation.
