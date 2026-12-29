# Voice assistant

In **Base** and **Full**, open **Assistant** and choose the microphone next to **Send**. You can dictate a draft without choosing a model. For spoken conversations, choose one local chat model first.

## Set up local recognition

Install a trusted build of [whisper.cpp](https://github.com/ggml-org/whisper.cpp) that includes **whisper-server**, plus a compatible speech model. These are separate downloads. Aether does not start or install the server. Set your default microphone in your operating system.

Run the server in a terminal on this computer. Replace the example model path with your own.

**Windows PowerShell**

```powershell
.\whisper-server.exe --host 127.0.0.1 --port 8178 -m "C:\Models\ggml-base.en.bin"
```

**macOS and Linux**

```sh
whisper-server --host 127.0.0.1 --port 8178 -m "$HOME/Models/ggml-base.en.bin"
```

For languages other than English, use a multilingual model and the language setting supported by your server. Keep the terminal open. Stop the server when finished.

## Choose how to speak

| Mode | How it works |
| --- | --- |
| **Push to talk** | Choose **Enable microphone**, then **Allow this session**. Hold **Hold to talk** while speaking. Release to put the words at the end of your draft. You can also focus the button and hold Space, or use **Record once** and **Finish**. Edit before sending. |
| **Hands-free** | Start with an empty composer and one local model. Choose **Start voice chat** and allow the microphone. Pause for about a second to send the question automatically. Listening resumes after the reply. |
| **Wake phrase** | Enter one to six words, then start voice chat. Begin each question with the phrase and speak it all together. For example, say “Hey Aether, what is a solar eclipse?” Only the question goes to the chat model. |

Clear pending project references before starting hands-free or wake mode. Spoken conversations stay in this session, even when saved chat history is enabled. Dictation becomes ordinary draft text once you review and send it.

The level meter indicates when the microphone is on. Speak for up to 30 seconds per turn. For a conversation, choose **Read replies aloud** to hear up to 4,000 characters per reply. This uses macOS’s installed system voice or [eSpeak NG](https://github.com/espeak-ng/espeak-ng) in its standard system location on Windows or Linux. Aether releases the microphone while it transcribes, waits for the model, or reads a reply. Use headphones around other people.

Choose **End session**, close the dialog, or switch away from Aether to stop listening. Sessions automatically end after ten minutes. The mode, wake phrase and read-aloud choice reset when you close the dialog.

## If microphone access changes

Aether asks for microphone access when you start Voice. It checks permission again before each recording, during the session and before sending a clip to the recognizer or returning a transcript. If the system reports that access is unavailable, Aether ends the session, releases the microphone and discards pending speech. Your existing typed draft stays in place. Audio already sent to the local recognizer cannot be recalled.

To try again, verify the default input and microphone access for Aether in your system settings. On Windows, check **Privacy & security → Microphone** and desktop app access. On macOS, check **Privacy & Security → Microphone**. On Linux, check the input device and any desktop or app restrictions. Reopen Voice and approve a fresh session. Some systems report changes only when the device stops delivering audio. End the session in Aether before changing permissions if you need capture to stop immediately.

## What stays local

- Aether tests the server with a second of synthetic silence before asking to use the microphone. The speech endpoint is fixed at `http://127.0.0.1:8178/inference`. Aether sends no credentials and follows no redirects. Only proceed if you trust the process on that port. A successful check cannot prove its identity.
- **All detected clips go to the local recognizer**, including speech that fails to match the wake phrase. Aether checks the phrase against the transcript before passing a matching question to Assistant. This is a convenience filter. Anyone nearby can activate it, and recognition can be wrong.
- Aether keeps microphone clips in memory and discards them after use. The recognizer and chat runtime are separate programs with their own logging and network settings. Stopping a session cannot recall input already delivered to them.
- Spoken questions and answers appear in the current session chat. Local conversation history and custom instructions follow your Assistant settings. A dictated draft can be sent to a cloud model only through the normal manual review and approval flow.
- **Offline lock** still allows loopback. Voice is unavailable in Aether's isolated Linux namespace because the host speech server is outside it. For network isolation, run all components together on a disconnected machine or VM.

## Troubleshooting

If the server check fails, verify the port, model path and support for multipart WAV uploads with JSON responses. Check that your default microphone is mono or stereo at 16–96 kHz and that Aether has OS permission. On macOS, use the packaged app with a microphone usage description. After changing system settings, start a fresh voice session. If the recognizer hears the wake phrase differently, try a more distinctive phrase or switch to **Push to talk**.
