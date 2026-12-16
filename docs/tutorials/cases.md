[Tutorials](README.md) / Software factory

# Catch a missing boundary case

The shipping service charges three credits per parcel with a nine-credit minimum. The old implementation passes a test for twelve parcels because that shipment costs 36 credits either way. Small orders expose the bug.

[![Catch a missing boundary case](../../website/assets/tutorials/cases.webp)](https://www.kaosharness.com/learn/cases)

**[Watch the narrated tutorial (0:59)](https://youtu.be/caY03zxhx0Q?t=0)** · [Read online](https://www.kaosharness.com/guides/cases) · [Reference guide](https://github.com/canivel/kaos/blob/main/docs/factory-cases.md)

## Before you start

Open a trusted test project in Software Factory and choose Advanced.

## 1. The test that missed a bug

We charge three credits per parcel, with a minimum of nine per shipment. Our test uses twelve parcels. It passes even when the code ignores the minimum.

Use a trusted project. In Advanced, give the worker one job. In this example it owns pricing.py. The starting function multiplies the parcel count by three.

## 2. Find the missing cases

I click Check assignments. Kaos recognizes the minimum in the request and suggests testing below, at, and above it. This step runs locally without calling a model.

Choose Check assignments. Kaos looks for constraints in each task and, for one worker, in the overall request. It suggests checking below, at and above the minimum. The preview uses no model calls and executes no project code.

## 3. Choose the examples

I add the suggestion to my review criteria and make it precise. For zero, one, and three parcels, the price stays at nine. Four parcels should cost twelve.

Select Add to criteria. Three parcels cost exactly nine credits. The rule applies to zero, one and two parcels too. Four parcels should cost twelve. Edit What to verify to reflect your actual policy.

## 4. Make the cases executable

These notes guide the worker. To enforce the rule, I put the examples in a separate acceptance test and select that command. Kaos runs both checks.

Create smoke.py and acceptance.py as shown in the reference guide. The first tests a normal shipment. The second tests smaller shipments and the transition at three. Set the two commands under Verification plan. Review the model and budget before starting.

## 5. Check the actual change

Here’s the fix. The total now uses the larger of nine credits or three times the parcel count. Both tests passed. This demo used a scripted worker and real checks.

Inspect Build details. Confirm the final check passed and read the patch. The new function should honor the minimum for all valid counts. Apply only when you are satisfied. Try changing your minimum and rerunning with revised examples.

## Check your result

Confirm both tests pass and inspect the proposed pricing change before applying it.

Kaos suggests cases from the wording of a request. It cannot infer every business rule. You choose the expected values and provide the executable checks. The recording uses a scripted worker with real local tests.
