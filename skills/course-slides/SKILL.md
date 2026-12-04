---
name: course-slides
description: Create or revise a self-paced lecture or practice deck. Deliver a PDF and its editable source.
---

# Course slides

Start with the topic and any supplied material. Preserve the format of an existing deck. For a new deck, use the bundled PDF renderer.

## Teach the example before asking the question

1. Pick one thing the learner should be able to do after reading. Choose a small example with visible inputs and a result the learner can check. For homework preparation, change the case and leave the assigned implementation or derivation for the learner.
2. Walk through the first case. Introduce each object before referring to it. Show one operation, the result, and why it follows. Keep the same names and numbers on the next slide so the reader can trace the change.
3. Name the concept once the reader has seen it. Write a title that identifies the step or states a specific result. Use literal sentences. Omit setup like “Let’s dive in” and titles that ask the reader to infer a rule you haven’t taught.
4. End with one fresh application the learner can attempt. When the request includes a quiz with solutions, put the answers in a separate file.

For example, before asking what happens across two calls to a Python function, teach what two names for one list mean. Show `items = [4]`, then `saved = items`, then `items.append(9)`. Both names now show `[4, 9]` because the append changed the one list they share. A later slide can use that fact to explain why a function’s list default survives a call.

## Render and read the deck

- Open each deck with a pale blue title slide. Use the lecture or practice label, the topic and, when helpful, one concrete question the lesson will answer. This slide opens the first section. Add a divider in the same style when the lesson moves to a different task or question. A short practice that works through one example can go straight from its title slide into the example.
- Follow the [renderer instructions](references/rendering.md). Keep teaching slides white. Choose an exhibit that helps the reader check the claim, such as a before/after table for a state change or a few lines of code for execution order.
- Use the bottom callout for the conclusion the example supports. Split a crowded page at a change in the reasoning. Keep labels readable at normal viewing size.
- Recompute the examples and run code snippets. Read the pages in order as a learner: could you explain each result using only what has appeared so far? Render and inspect every page for clipping, missing symbols, or code that loses its indentation. Deliver the PDF and its editable source together.
