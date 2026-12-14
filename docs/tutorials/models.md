[Tutorials](README.md) / Desktop

# Select a model and recover a failed turn

A failed turn can leave useful edits on disk. Check the last action before switching models so the replacement can continue without repeating a write.

[![Select a model and recover a failed turn](../../website/assets/tutorials/models.webp)](https://www.kaosharness.com/learn/models)

**[Watch the narrated tutorial (0:33)](https://youtu.be/-pLA_oJlpKA?t=175)** · [Read online](https://www.kaosharness.com/guides/models) · [Reference guide](https://github.com/canivel/kaos/blob/main/docs/harness.md)

## Before you start

Sign in to a provider or configure a local model. Each agent advertises its own model choices.

## 1. Pick an agent

Choose the agent under the message box. For the built-in agent, put your preferred model first in Settings.

To inspect the order from a terminal, run kaos models. Use kaos models choose to change it interactively.

## 2. Review fallback choices

Check the model order and permissions. A fallback can send project data to another provider, so choose only models you trust.

## 3. Inspect this session

If an agent rejects a model, enter the model command in that chat. Copy an identifier that the agent actually offers.

For Claude through ACP, Kaos can remove the extended context suffix and retry the same model once, if advertised and no work has started.

```
/model
```

## 4. Resume deliberately

Select the supported identifier. Check for earlier edits and tool activity before resending the request.

Replace MODEL_ID with an item from the list. If the adapter has no picker, change its configuration and start a fresh conversation.

```
/model MODEL_ID
```

## Check your result

The selected model answers a small read-only question. An error after a write or permission prompt needs your review before retrying.

Look for the last successful tool result and inspect the working tree. Retry only the unfinished work.
