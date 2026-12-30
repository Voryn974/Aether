# Privacy & keys

Both editions start with external access off. Open **Privacy & keys** from the sidebar or select the access indicator at the top of the window. Using an installed model does not require a cloud account.

## Change settings by keyboard

Use **F6** or **Shift+F6** to move between panes. **Tab** moves between controls. Press **Space** to change a switch and **Escape** to cancel a review. After confirming, listen for the switch state or check the access indicator. Aether ignores repeat activations while it saves the change. If the response is interrupted, it asks the desktop service for the current setting.

Editing a different permission leaves unrelated key fields and expanded sections open. Turning Cloud APIs off clears the provider fields and disconnects your keys. Leaving the page discards unsubmitted keys. Permission reviews close when the session’s external access expires.

## Choose what can leave the app

| Switch | What it enables | What it keeps separate |
| --- | --- | --- |
| Cloud APIs | Requests you approve to OpenAI, Claude or Gemini, including provider model lists | No Inbox refresh, market feeds or model downloads |
| Model downloads | Public Hugging Face searches, repository metadata and approved model transfers | Hardware readings stay on your device |
| Inbox connections | Read-only refreshes for accounts you connect, on demand or at your chosen interval | AI drafting requires a separate model selection and cloud review |
| Market data | Approved public price, sentiment and news requests | No trading access. AI receives data only through a reviewed research request |

Expand **Cloud access by feature**. Choose **Block** for any feature that should stay local, such as Inbox drafts, Obsidian writing, Studio images or the Journal in Full. A block cancels pending cloud work for that feature and invalidates outstanding approvals. Blocking Inbox drafts still permits read-only Inbox refreshes if you enabled those separately.

Moving a draft between tools stays local. If you then request a cloud response, the destination tool's permission applies. For example, a draft moved from Inbox to Committee uses the Committee permission when you submit it.

**Ask first** restores the review step. It never enables Cloud APIs on its own. These choices last for the current workspace session. Turning Cloud APIs off disconnects the active keys and cancels cloud requests. Saved keys stay in your OS account. A cancellation cannot recall text already sent or reverse provider charges.

**Uninstall** at the bottom of this page lists what Aether stored and lets you [choose what to remove](uninstall.md).

**Aether updates** are not one of these switches. Aether contacts GitHub when you choose **Check now**, or once a day if you turn that on under **Updates**. **Lock for session** blocks it. See [updates](updates.md#when-aether-contacts-github).

## Connect a provider

1. Turn on **Cloud APIs** and confirm. Enter your own provider API key in the matching password field.
2. Choose **Add key**. Where a supported OS credential store is available, Aether also saves the key there until you delete it. To remove one provider’s key, use the delete button beside its field.
3. Expand its chat models to choose a built-in suggestion, add a model ID or approve a provider lookup. See [cloud model choices and effort](cloud-models.md).
4. Choose your model in the feature you want to use. Check the recipients, settings and text before approving.

### Keep keys on this device

**Keep keys on this device** is on by default when Aether detects a supported system store. Adding a key saves it in that store, on this computer only. The next time you turn on **Cloud APIs**, Aether reconnects your saved keys. This works after a restart, an update, **Clear session**, a profile lock or 30 minutes without interaction. A saved key stays until you delete it.

- Aether still starts with Cloud APIs off. It reads the store only after you turn the switch on or choose **Load saved key**, and every request still needs your approval.
- Turn **Keep keys on this device** off to use new keys for one session only. This applies to every profile on the computer. Keys you saved earlier stay in the store and stop reconnecting until you turn the switch on again. Turning it on also saves the keys that are connected at that moment and replaces any different saved copy.
- If Aether cannot read the saved choice, it treats the switch as off and says so. Deleting `cloud-keys.json` resets the switch to on.
- Turn it off before adding a key on a shared OS account.

### Manage a saved key

Expand the provider’s entry for the store. The supported stores are Windows Credential Manager, macOS Keychain and Linux Secret Service. Linux needs the system `libsecret-1` library, a local D-Bus session and an available Secret Service keyring.

- **Save a copy** writes the connected key to the OS store. Confirm replacement of any saved copy for this provider and profile.
- **Load saved key** connects the saved copy for this session after confirmation. Use it if a saved key could not reconnect. Aether never displays its value. The OS may also request permission or an unlock. macOS can ask again after an Aether update.
- **Delete saved key**, or the delete button beside the key field, removes the saved copy and disconnects the current session key for this provider. You can delete a saved copy with Cloud APIs off. To revoke the key itself, use the provider’s account controls.

Aether uses the active profile’s identifier and provider to select the OS record. The OS account controls access. Other software running under that account may also have access. Saved copies survive **Clear session**, external permission lock and app restarts. Delete them before discarding a profile or uninstalling. These controls are for AI provider keys only. Inbox tokens stay in memory.

If a store is unavailable, locked or fails, the key works for the current session only and Aether says so. This includes Linux desktops without a keyring. Aether has no plaintext file fallback. A failed load does not silently connect another provider.

## Review and redact a prompt

1. Select a cloud model and start the request. Check each listed provider, destination hostname, model, selected effort or voice, and the exact prompt. Global instructions that apply to the request appear in the preview.
2. For an optional local scan, choose **Check sensitive data**. Aether looks for patterns such as email addresses, phone numbers, credentials, some IDs, long card numbers and IPv4 addresses. The check makes no network call. It can miss sensitive details and flag ordinary numbers. Review the entire prompt yourself.
3. Choose **Apply redactions** to use the proposed placeholders, or **Keep current text**. **Edit text** lets you make your own changes. Choose **Review edits** and read the final copy. **Restore original** discards your changes.
4. Choose **Send once**, or cancel. No cloud request starts while an edit or redaction preview is awaiting your choice.

Edits in a single-send review apply to that outgoing copy. Your original draft, notes, custom instructions and local model inputs remain separate. If several cloud recipients share the same prompt, one edit applies to the group shown above it. Committee recalculates a configured budget after edits. Each approved cloud call is bound to its feature, provider, model, settings, reviewed text and any earlier messages shown. A new send needs a new review.

### Earlier messages in Assistant

Cloud models receive only the new prompt by default. Aether never sends earlier messages from a chat unless you turn on **Cloud context** for that chat.

1. In Assistant, select a cloud model and choose **Cloud context off** beside the message box. It changes to **Cloud context on**. This step sends nothing.
2. Write your next message and send it. The review lists every earlier message under **Earlier messages**, in full and in order, above the new prompt. Those messages and the new prompt are the only chat text covered by the approval.
3. Choose **Send once**, or cancel. To leave the earlier messages out, cancel and choose **Cloud context on** to turn it off again. The list is read-only, and **Check sensitive data** covers only the new prompt.

What Aether includes:

- Each cloud model gets only its own completed replies and the questions it answered, from the last six turns of the open chat and up to 40,000 characters. Replies from local models or other cloud models stay out.
- If you edited or redacted a prompt in its review, the whole approved copy is repeated instead of your original message, including any project references or custom instructions it contained. Otherwise only your message is repeated, without its one-time project references or custom instructions. A reply can still quote them.
- Chats reopened from [saved history](profiles.md) work the same way, including the opt-in and the full review. Aether saves only whether you approved each question exactly as written. Turns whose request you edited or redacted during a cloud review stay out after reopening, because the edited copy is never saved. Turns saved by versions without this record and chats added from a project transfer also stay out.

Aether checks that the request matches the reviewed messages exactly and refuses it if anything changed. Cloud context turns off when you open another chat, move the chat to a project, clear the session, select only local models or turn off Cloud APIs. Repeated messages count as input again, so longer chats can cost more. Committee, Agents and other features never use this setting.

### Market research

Review the team, symbols and sources. You can edit or check the question and selected discussion excerpts before approving the round. These edits apply to all roles in that round. They stay when you close the review, change the team, switch to a local model or retry, until you choose **Restore original**, start a **New thread** or clear the session. Your draft in the message box keeps its original wording until you run the round. After you remove everything the local check flags, later excerpts and changed drafts start with the same check applied. Read them again, because the check can miss details. Changes you typed yourself, such as hiding a name, are not reapplied once the draft or excerpts change. Changing the team always clears the cloud approval. Check symbols and sources separately because editing the question in the review does not reselect them.

- Select **Show the exact prompt before each cloud call** to inspect and optionally edit each completed prompt, including the newly fetched evidence and any earlier replies. A change to the question or excerpts carries over to the roles after it. If Aether cannot tell how your edit changed them, it stops the remaining roles and says so.
- Alternatively, explicitly allow one round. This approves the listed recipients and role settings once. New market observations arrive after approval. The Skeptic and Chief can receive up to 480 characters from each earlier reply, including local replies. Select individual reviews if you need to see those excerpts before they leave the device.

Any follow-up or retry requires a new approval. AI-generated information cannot be taken as financial advice.

## Check destinations and stop access

**Request monitor** shows the latest 100 external HTTP attempts made by Aether, with a local time, feature, destination hostname and route. It refreshes while open. Filter by feature or choose **Refresh**. An entry can represent a connection that failed before sending, a polling request or an approved download redirect. It does not prove a provider received a particular message.

The monitor excludes prompts, account identifiers, API keys, URL paths, query strings, proxy addresses and response bodies. **Clear monitor** removes its entries without stopping work. **Session activity** separately lists actions such as key changes. **Clear session** removes both lists and disconnects active services.

**Lock for session** disables new external requests in Aether until restart. It cannot restrict independently running Ollama, LM Studio, ComfyUI or other processes. For stronger isolation, see [network isolation and offline launches](isolation.md).
