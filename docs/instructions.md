# Custom instructions

Set a response style once for the entire app. In the Assistant sidebar choose **Custom instructions**, add your own rules or select the **Professional** and **No emojis** presets, then choose **Save and enable**. The preview shows a local example. Your next request will include the saved rules without any extra steps.

```text
Use professional language only.
Do not use emojis.
Start with a short answer. Separate known facts from estimates.
```

Aether adds these instructions once to each new request. They guide the model, which can make mistakes or ignore them. Keep the instructions short. Rules such as “always return a poem” can interfere with a structured response that needs to be parsed.

![Global rules and their preview](screenshots/custom-instructions.png)

## Where they apply

| Destination | Behavior |
| --- | --- |
| Assistant | Applies to each chosen chat model, including comparisons. Reusing an earlier prompt uses the current rules. |
| Committee | Applies to each selected member, reviewer and synthesis request. |
| Agents and Market desk | Combines the same style rules with the role’s task and any shared excerpts. |
| Inbox and Obsidian | Applies to draft generation, refinement and questions about chosen notes. |
| Create studio | Enable **Also apply to creative prompts** to include the rules with image, video and generated sound prompts. Speech reads exactly the text entered. |

<!-- full:start -->
In Aether Full, AI tools for the calendar, food log, meal plans, workouts and journal use the same preferences. Local calculations, label recognition and saved entries are independent of these instructions.
<!-- full:end -->

## Privacy and control

- **Apply to cloud models too** is on by default when you save for the first time. This setting does not connect a provider. Cloud access starts off and requests need approval. Uncheck this setting and save to keep your preferences with local models alone. A mixed request can have different local and cloud previews.
- Aether normally displays the full prompt before cloud confirmation. In [Market research](market.md), you can explicitly approve up to six future calls and their inter-role excerpts in one review. Choose individual approval there to inspect each exact prompt. Inspect any quoted messages, notes, earlier answers or personal context. Never put passwords, secrets or API keys into your instructions.
- Aether saves up to 4,000 characters in `~/.aether/instructions.json` on this computer. The file is unencrypted. **Clear session** leaves saved preferences in place. Turn off **Use custom instructions** and save to pause them. **Delete instructions** removes the saved file after confirmation. It cannot retract previous requests.
- Instructions count toward each model’s input allowance. The managed GGUF chat worker accepts a complete prompt up to 6,000 characters by default, or more with a [longer context](models.md#context-and-answer-length). Other chat requests allow up to 32,768 characters. A model can have a smaller token limit. Shorten the rules, task or selected context if needed.

The [model guide](cloud-models.md) explains provider selection and effort. Run `python -m tests.instructions_smoke` with the desktop dependencies to exercise changes, local and cloud previews, comparisons, opt-out and deletion against synthetic providers.
