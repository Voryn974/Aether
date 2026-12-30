# Cloud chat models and reasoning effort

Start in **Privacy**. Enable cloud access and add an API key for the provider you want to use. A consumer chat subscription may require separate API billing. The [offline launch modes](isolation.md) keep cloud access locked.

## Choose a chat model

Open the provider’s **chat models** panel. The built-in entries are suggestions. The provider decides which models your account can use.

- **Refresh from provider** asks for permission to list models. Aether makes one read-only request with the selected provider’s session key. The request includes no prompt, chat history, notes or device details.
- **Add by API model ID** lets you enter an exact identifier from your provider’s API documentation. Select **Add model** to register it locally for the session. This step makes no API call. Use the ID alone, without a URL or the Gemini `models/` prefix.
- Choose a model from a chat selector before confirming a generation. A listing cannot guarantee that the account has permission to run that particular model on the chat endpoint.
- **Restore defaults** removes the extra entries from the session list. Disabling cloud access clears session keys and restores the built-in lists.

Manual IDs are limited to 128 lowercase ASCII letters, digits, hyphens and periods, with a provider-specific prefix. Aether accepts OpenAI `gpt-` and numbered `o` models, Anthropic `claude-` models and Google `gemini-` models. Model provider URLs, fine-tune paths and known specialized media IDs are excluded. [Studio media routes](generation.md) have their own fixed choices.

## Adjust reasoning effort

**Default** leaves reasoning settings out of the request. The provider controls the model’s thinking behavior. Default can still use reasoning tokens.

On supported models, select **Low**, **Medium** or **High**. Higher effort may take longer and cost more. Aether keeps the requested cloud chat output limit at 4,096 tokens. Reasoning can consume some of that allowance, leaving less room for the visible answer. Assistant shows a notice below a reply that was cut off at the limit. Local chat and media generation use their own settings.

The slider hides levels known to be incompatible with a model family. For new versions the available levels are estimates. The provider can still reject a level. If this happens, review the error and choose **Default** before deciding whether to send a new request. Aether never retries a rejected generation automatically or switches to another model.

## Provider contracts

| Provider | Model catalog | Explicit effort setting |
| --- | --- | --- |
| OpenAI | [List models](https://developers.openai.com/api/reference/resources/models/methods/list) | [Responses](https://developers.openai.com/api/reference/resources/responses/methods/create) uses `reasoning.effort`. |
| Anthropic | [List models](https://platform.claude.com/docs/en/api/models/list) | [Messages](https://platform.claude.com/docs/en/build-with-claude/effort) uses `output_config.effort` and [adaptive thinking](https://platform.claude.com/docs/en/build-with-claude/thinking/reference/configuration) on compatible models. Opus 4.5 takes the effort field alone. |
| Google | [List models](https://ai.google.dev/api/models) | [GenerateContent](https://ai.google.dev/api/generate-content) uses `generationConfig.thinkingConfig.thinkingLevel` on [supported models](https://ai.google.dev/gemini-api/docs/thinking). |

Refresh uses the existing fixed HTTPS hosts and header authentication. It accepts one page up to 4 MiB, keeps the first 512 distinct candidate IDs in provider order and ignores extra page tokens. Gemini entries must advertise `generateContent`. Refresh adds candidates to the current list, so older entries may remain. Restore defaults first to start with a fresh list. A provider’s API can list models that require a different endpoint or additional access.

Run `python -m unittest tests.test_cloud_models` for simulated catalog and chat requests. These tests use no network services or live accounts.
