# Voxkey

**Hold a key, speak, let go, and your words appear wherever you are typing.**

Voxkey is a small, private voice-dictation app for Windows. It runs **fully offline on the CPU**: no cloud service, no account and no GPU are needed. It works in any Windows program that accepts pasted text, such as Word, Outlook, Chrome, Teams, VS Code or Notepad.

[![Watch the Voxkey demo video (46 seconds)](docs/video/demo_poster.jpg)](https://github.com/user-attachments/assets/c140e627-c5d9-41a3-a0e5-4d1f950eb5dd)

---

## How it looks

Voxkey is a small dark pill that floats above your other windows. The coloured dot shows the state:

| State | Screenshot | What it means |
|---|---|---|
| Starting | ![loading](docs/screenshots/loading.png) | The speech model is loading (about 10 seconds, once per start). |
| Ready | ![idle](docs/screenshots/idle.png) | Waiting. Hold **Right Ctrl** to dictate. |
| Recording | ![recording](docs/screenshots/recording.png) | Listening. The bars move with your voice. |
| Transcribing | ![transcribing](docs/screenshots/transcribing.png) | Turning your speech into text. |
| Done | ![done](docs/screenshots/done.png) | The text was pasted. The window shows it for 3 seconds. |

- **Move the window:** drag it with the left mouse button. Voxkey remembers the position.
- **Quit:** right-click the window and choose **Quit Voxkey**.
- **Keep your cursor:** clicking the window never takes the cursor away from the text box you are typing in.
- **Sound cues:** a short high beep means recording started; a low beep means recording stopped.

---

## How to use it

1. Start Voxkey by double-clicking **`Voxkey.lnk`** (see [Installation](#installation-from-scratch) for how to create the shortcut).
2. Wait for **"Hold Right Ctrl to dictate"**.
3. Click into any text box.
4. **Hold Right Ctrl**, speak, then **let go**.
5. About 2–3 seconds later, the text appears at the cursor.

While Voxkey runs, Right Ctrl is reserved for dictation. Left Ctrl keeps working normally.

### Use cases

- **Emails and chat messages:** Outlook, Gmail, Teams, WhatsApp Web, Slack.
- **Documents and notes:** Word, Google Docs, OneNote, Notion, Notepad.
- **Prompts for AI assistants:** dictating long, detailed prompts is faster than typing them.
- **Search boxes and forms:** anywhere you can paste text.
- **Code comments and commit messages:** in VS Code or a terminal that accepts Ctrl+V.
- **Giving your hands a rest:** less typing during long writing sessions.

---

## How it works

```
Hold Right Ctrl ──► record microphone (16 kHz mono) ──► release key
      ──► faster-whisper speech model on the CPU ──► text
      ──► copy text to clipboard ──► send Ctrl+V (the text stays on the clipboard)
```

- **Hotkey:** `pynput` (a Python keyboard library) watches for Right Ctrl in every window.
- **Recording:** `sounddevice` records the microphone at 16 kHz mono, the format Whisper expects, so no conversion is needed. The microphone stays open and keeps the last 0.3 seconds of sound (a *pre-roll*), so the first syllable is never cut off.
- **Speech to text:** [faster-whisper](https://github.com/SYSTRAN/faster-whisper), a speed-optimised version of OpenAI's Whisper model. The model loads **once** at startup and is warmed up, so every dictation is equally fast.
- **Silence filter:** VAD (voice activity detection) removes silence before transcription. This prevents Whisper from inventing text, such as "Thank you.", when nothing was said.
- **Pasting:** the text is copied to the clipboard and pasted with Ctrl+V. This works in almost every program and is much faster than typing key by key. The dictated text stays on the clipboard afterwards, so if no text box had the cursor, you can click one and press Ctrl+V to paste the dictation yourself. To keep what you had copied before instead, set `restore_clipboard = true` (see Settings).
- **Filler words:** Whisper usually leaves out "um", "uh" and similar sounds on its own.

---

## Model and speed

### Why the CPU, not the GPU

Voxkey runs on the CPU with **int8** (8-bit whole numbers, which are faster and lose very little accuracy). This works on any Windows computer, needs no graphics card and no large NVIDIA CUDA installation, and is fast enough for dictation on an ordinary laptop. Small or older laptop GPUs often bring little or no speed gain for this model size.

### Measured speed

The times below come from one reference laptop: an Intel Core i5-10210U (a 2019 mid-range laptop CPU with 4 cores), 8 GB RAM, using a 6.3-second spoken sentence (best of 3 runs). Faster CPUs will be quicker, older ones slower.

| Model | Beam size | Time per sentence | Notes |
|---|---|---|---|
| `base.en` | 1 | 0.8 s | Fastest; weaker on names and punctuation |
| `small.en` | 1 | 2.2 s | |
| `small.en` | 2 | 2.8 s | |
| `small.en` | 3 | 2.8 s | |
| **`small.en`** | **5** | **2.7–2.9 s** | **Current setting**: most accurate of these |
| `small.en` + vocabulary prompt | 1 | 2.4 s | The vocabulary prompt costs about 0.2 s |

Other measurements:
- **Startup:** about 10 seconds until "Ready" (model loading and warm-up).
- **Idle CPU use:** 0% while waiting for the hotkey.
- **During transcription:** the CPU briefly runs at full speed for 2–3 seconds, then returns to idle. This short peak is normal.
- **Memory:** the `small.en` model needs roughly 0.5 GB of RAM.

### What "beam size" means

The beam size is how many candidate transcripts Whisper keeps and compares while writing each word. With **1**, Whisper keeps only its single best guess at each step, which is fastest. With **5**, Whisper compares five candidates and makes fewer mistakes on unclear words, at about 0.6 seconds of extra time. Going from 2 up to 5 costs almost nothing extra, so 5 is the sensible choice once you accept any beam search. 5 is also faster-whisper's own default.

### How the speech model was chosen

**The rule.** Dictation must feel fast, but accuracy matters more: fixing a wrong word by hand takes longer than the second or two a faster model saves. So a faster model would replace Whisper `small.en` only if it was at least as accurate on real dictation.

**The steps.**

1. **Shortlist faster models** from published benchmarks: Moonshine (tiny, base and medium), NVIDIA Parakeet TDT 0.6B, and the smaller Whisper `base.en`.
2. **First check with a clear computer voice:** 10 sentences spoken by the Windows built-in voice. All models did well, so this check could not decide.
3. **Final test with real speech:** 10 recordings of the author's own dictation voice, 110 words in total, from one-word replies to long sentences. Every model heard the same recordings on the same laptop, with the same settings.
4. **Measure two things for each model:** the wait after each dictation, and the word error rate.

**Word error rate** is the share of words that come out wrong, missing or extra, compared with what was actually said. Lower is better. Punctuation and capital letters are ignored when counting.

**Results on real speech:**

| Model | Average wait | Word error rate |
|---|---|---|
| **Whisper `small.en` with vocabulary hint (chosen)** | 3.4 s | **1.8%** |
| Whisper `small.en`, no hint | 3.1 s | 5.5% |
| NVIDIA Parakeet TDT 0.6B | 1.1 s | 6.4% |
| Whisper `base.en` | 1.1 s | 10.0% |
| Moonshine base | 0.4 s | 10.9% |
| Moonshine medium | 1.0 s | 13.6% |
| Moonshine tiny | 0.2 s | 16.4% |

**What the results show.** The other models were 3 to 17 times faster, but made 3 to 9 times more mistakes on real speech. Whisper `small.en` was the clear winner on accuracy.

**Whisper's vocabulary hint adds a further gain.** Whisper accepts a short list of names and terms (the `vocabulary` setting) and then spells them correctly. Even without the hint, Whisper `small.en` was the most accurate model. Adding the names and terms Whisper kept mishearing cut its mistakes from 5.5% to 1.8%, at a cost of about 0.3 seconds.

**Keep in mind.** The test used one speaker and one laptop (Intel Core i5-10210U, 4 cores). Other programs were running during the test, so the waits are a little longer than on an idle laptop.

---

## Settings: `config.toml`

Open `config.toml` with Notepad, change a value, save, then restart Voxkey (right-click the window → **Quit Voxkey**, then start it again).

| Setting | Current value | What it does |
|---|---|---|
| `model` | `"small.en"` | The speech model. `"base.en"` is about 3× faster but less accurate. A model not yet on disk is downloaded once. |
| `cpu_threads` | `0` (automatic) | How many CPU threads transcription uses. `0` picks about one per physical core. Set a number, for example 2, to leave more CPU for other programs, at the cost of slower dictation. |
| `beam_size` | `5` | How many candidate transcripts Whisper compares. 1 = fastest, 5 = most accurate. |
| `vocabulary` | `"Ibrahim Sobh, Voxkey, Claude, Claude Code, Wispr Flow, Whisper, README, log, logs, log file, docs, mockup, mockups."` (the author's own list; replace it with your own words) | Names and terms Whisper should spell your way, written with correct capitals and punctuation, separated by commas. Add any word Whisper keeps mishearing. See [How the speech model was chosen](#how-the-speech-model-was-chosen). |
| `min_speech_seconds` | `0.3` | Key presses shorter than this are ignored, to avoid made-up text from accidental taps. |
| `trailing_space` | `true` | Adds a space after each dictation, so the next dictation does not stick to the last word. A full stop is not added, because Whisper already ends sentences with its own punctuation. |
| `restore_clipboard` | `false` | `false`: the dictated text stays on the clipboard, so a dictation that landed nowhere can be pasted again with Ctrl+V. `true`: whatever you had copied before is put back after the paste (text only). Earlier copies are also in Windows clipboard history (Win+V), when turned on in Windows Settings. |

If `config.toml` contains a typing mistake, Voxkey stops at startup and writes the problem to `voxkey.log`.

---

## Privacy

- **All speech is processed on your own computer.** No audio or text is sent anywhere.
- **No internet is used after the first download.** The speech model is downloaded once from Hugging Face and then loaded from disk. Hugging Face usage reports are switched off.

---

## Installation (from scratch)

Requires Windows and Python 3.11 or newer (tested with Python 3.13).

Run these commands in PowerShell:

```powershell
# 1. Download Voxkey and go into its folder
git clone https://github.com/IbrahimSobh/Voxkey.git
cd Voxkey

# 2. Create a private Python environment and install the libraries
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt

# 3. Create the Voxkey.lnk shortcut (add -Startup to also start Voxkey at every Windows login)
powershell -ExecutionPolicy Bypass -File make_shortcut.ps1
```

Without git, you can instead download the code as a ZIP file from the green **Code** button on GitHub, unpack it, and run steps 2 and 3 inside the unpacked folder.

The first start downloads the speech model (about 460 MB for `small.en`). After that, Voxkey works offline.

For daily use, just double-click `Voxkey.lnk`. The shortcut runs the first command below for you, so typing a command is only needed for troubleshooting.

To start Voxkey from PowerShell instead, first go to the Voxkey folder (the folder that contains `voxkey.py`), then run one of the two commands:

```powershell
cd path\to\Voxkey

# with no console window: only the floating window appears (messages go to voxkey.log)
.venv\Scripts\pythonw.exe voxkey.py

# with a console window: messages appear on screen (useful for troubleshooting)
.venv\Scripts\python.exe voxkey.py
```

"Messages" are the lines Voxkey prints while working: the settings in use, how long each transcription took, the transcribed text and any errors.

To preview the floating window without loading the speech model, run `.venv\Scripts\python.exe overlay.py`. The preview cycles through every state.

---

## Files

| File | Purpose |
|---|---|
| `voxkey.py` | The app: hotkey, recording, transcription and pasting |
| `overlay.py` | The floating window |
| `config.toml` | Your settings |
| `requirements.txt` | Python libraries: faster-whisper, sounddevice, numpy, pyperclip, pynput |
| `make_shortcut.ps1` | Creates `Voxkey.lnk`, the shortcut that starts Voxkey with no console window |
| `LICENSE` | The MIT license |
| `voxkey.log` | Messages with date and time: settings, each dictated text and its transcription time, errors. At startup, a log over 1 MB is renamed to `voxkey.old.log` (replacing the previous one), so the two files together stay under about 2 MB. |
| `window.json` | The saved window position (created after the first drag) |
| `docs/screenshots/` | The pictures in this README |
| `docs/video/` | The demo video (`Voxkey_demo.mp4`) and its preview picture (`demo_poster.jpg`) |

---

## Known limits

- **Programs running as administrator:** these ignore Voxkey's hotkey and paste, unless Voxkey also runs as administrator.
- **Clipboard content is replaced:** a dictation replaces whatever you had copied. Press Win+V to get earlier copies back (Windows clipboard history must be turned on), or set `restore_clipboard = true`. Even then, images and copied files can't be put back.
- **No text cursor:** Voxkey can't tell whether a text box has the cursor. If none has it, the paste does nothing; click a text box and press Ctrl+V.
- **Clipboard history:** Windows clipboard history (Win+V) keeps a copy of each dictation.
- **Language:** the `.en` models understand English only.
- **Repeated phrases:** a repeated phrase, such as "we should, we should", is typed as spoken.

## Troubleshooting

| Problem | What to do |
|---|---|
| Nothing is pasted | Check that the dot is green before you dictate. Check `voxkey.log` for errors. |
| "Voxkey is already running" | Voxkey is already open. Look for the pill near the bottom of the screen. |
| Names are spelled wrong | Add the names to `vocabulary` in `config.toml`. |
| Dictation feels slow | Set `beam_size = 1`, or `model = "base.en"`, in `config.toml`. |
| Other programs stutter during dictation | Set `cpu_threads = 2` in `config.toml`. |
| Paste fails in one specific program | That program may be running as administrator (see Known limits). |

---

## License

Voxkey is released under the [MIT License](LICENSE): free to use, change and share, also commercially, as long as the copyright notice is kept.

The parts Voxkey builds on have their own licenses: the Whisper `small.en` model as converted by Systran (MIT), faster-whisper, CTranslate2, onnxruntime, sounddevice and the bundled Silero VAD silence filter (MIT), pyperclip and numpy (BSD) and pynput (LGPL v3).
