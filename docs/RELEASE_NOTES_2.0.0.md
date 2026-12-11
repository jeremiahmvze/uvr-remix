## UVR Remix 2.0.0: now on the UVR 6 engine

UVR Remix is a Mac front end for Ultimate Vocal Remover. Version 2 moves it from UVR 5.6 onto the UVR 6 engine.

**Apple Silicon only. Unsigned.**

### What's new
- **UVR 6 engine.** Runs on the Apple GPU (MPS), with newer model families such as BS/Mel-Band Roformer, MDX23C and SCNet in the model catalog.
- **Install from Hugging Face.** Paste a Hugging Face model link on the Models tab to install it. This works for repos that include a UVR model card (`uvr.json`).
- **Finished Results player.** Play the stems from any finished separation, with per-stem volume, pan, mute and solo.
  - **Practice:** loop an A/B section and move the key ±12 semitones. Vocals keep their formants and drums are left untouched.
  - **Export Mix:** writes exactly what you hear to a WAV beside the stems.
- **Ensemble builder.** Combine any models, with per-model weights for the algorithms that use them. You can save and reload your ensembles.
- **Tools tab.** All 14 UVR 6 Audio Tools:
  - Change Pitch, Time Stretch, Key & Tempo Match, Audio to MIDI and Matchering
  - Apollo Restore, Denoise Recording (Historical), and Upscale Audio (UniverSR, AudioSR)
  - Align Inputs, AutoMashup, Phase Swapper, Separate Voices (MedleyVox) and Manual Ensemble
- **Your v1 setup carries over.** The first launch brings over your settings, presets, saved ensembles and skin. Downloaded models are shared with v1, so nothing downloads twice.

### Good to know
- **Models download on first use.** None are bundled.
- **Tools that need a model you provide:**
  - **Apollo Restore** has no built-in download list in UVR 6. Choose your own Apollo model file, or install one from Hugging Face.
  - **Audio to MIDI** needs a MIDI model installed from Hugging Face.
- **Experimental on Mac:**
  - **Upscale Audio (AudioSR)** is a 6 GB model download and is untested on Apple Silicon.
  - **Upscale Audio (UniverSR)** can run out of Apple GPU memory, and on the CPU it is very slow.
  - If a tool fails on the GPU, turn off **Use Apple GPU** for that tool. Separate Voices (MedleyVox) needs that too on some Macs.
- **v1.0.0 stays available** if you need the UVR 5.6 version.

### Install
1. Download `UVR-Remix-2.0.0.dmg` (or the `.zip`) and drag **UVR Remix** to Applications. This replaces v1; your settings and models stay put.
2. The app is not signed, so macOS blocks the first launch. Either:
   - open **System Settings → Privacy & Security**, scroll down and click **Open Anyway**; or
   - run this in Terminal:
     ```
     xattr -dr com.apple.quarantine "/Applications/UVR Remix.app"
     ```

### Credits
- Built on [Ultimate Vocal Remover](https://github.com/Anjok07/ultimatevocalremovergui) UVR 6 by Anjok07 and aufr33 (MIT License).
- The models belong to their respective authors.
