# Source Recipe: Multimodal Inputs (Screenshots, PDFs, Audio / Transcripts)

`writing-voice-intake` treats multimodal attachments as first-class inputs alongside text.

## Screenshots & Images of Threads / Docs

1. **Verify speaker identity first:** If the image shows multiple participants (e.g., iMessage, Slack, Teams, LinkedIn, Gmail), ask the user which side/color/handle is theirs if not already obvious.
2. **Transcribe only the user's lines:** Ignore timestamps, read receipts, reaction badges, navigation chrome, and other people's messages (use others' bubbles only as ephemeral `thread_context`).
3. **Tag `modality: "screenshot"`:** Treat mechanics (lowercase, emoji, line breaks, punctuation) as written signal, noting if mobile keyboard autocorrect appears to be active.

## PDFs (Reports, Essays, Letters, Exported Threads)

1. Extract only sections authored by the user (skip shared templates, cover pages, or co-authored boilerplate unless confirmed).
2. Classify appropriately — polished memos/articles usually map to `long-form` or `email` rather than chat registers.

## Audio, Voice Memos & Transcripts

Tag all speech-derived input as `modality: "spoken"` and extract **vocabulary, recurring turns of phrase, directness, analogies, and tone** per the Modality Weighting Rules in [../sample-contract.md](../sample-contract.md).
