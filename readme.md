# 🤖 NALA

## The Ultimate Cross-Platform Personal AI Assistant

A real-time voice AI that can hear, see, understand, and control your computer on any OS. Supporting Windows, macOS, and Linux. Local execution. Zero subscriptions. Engineered for total autonomy.

---

## ✨ Overview

NALA represents the next generation of personal AI assistance, combining voice, memory, and system control in a flexible, robust, and adaptive workflow across the operating system. It bridges the gap between the operating system and human intent. Through natural dialogue, NALA analyzes your screen, processes uploaded documents, and executes complex workflows with a brand-new, adaptive interface.

It is not just an assistant — it is an extension of your digital life.

---

## 🚀 Capabilities

### Core Features

| Feature | Description |
| --- | --- |
| 🎙️ Real-time Voice | Ultra-low latency conversation in any language |
| 🖥️ System Control | Launch apps, manage files, and execute terminal commands |
| 🧩 Autonomous Tasks | High-level planning for complex, multi-step goals |
| 👁️ Visual Awareness | Real-time screen processing and webcam vision |
| 🧠 Persistent Memory | Deeply remembers your projects, preferences, and personal context |
| ⌨️ Hybrid Input | Seamlessly switch between keyboard typing and voice commands |

---

## 🆕 What’s New in NALA

- 📂 Advanced File Handling — New support for direct file uploads. Drop PDFs, source code, or images into the assistant to have them analyzed, summarized, or edited instantly.
- 🎨 Adaptive & Flexible UI — A complete overhaul of the interface. The new UI is fully resizable and responsive, with transparency controls and customizable layouts.
- 🐧🍎 Refined Cross-Platform Stability — Major fixes for macOS and Linux compatibility. Core system actions are more consistent across all major operating systems.
- ⚡ Optimized Core Engine — Significant performance boost in tool-calling logic and response generation, resulting in a faster interaction speed.

---

## ⚡ Quick Start

```bash
git clone https://github.com/FatihMakes/NALA.git
cd NALA
pip install -r requirements.txt
playwright install
python main.py
```

> ⚠️ Installation Note: To keep the repository lightweight, some OS-specific dependencies are not bundled in `requirements.txt`. If you run into a `ModuleNotFoundError`, install the missing package via `pip install <module_name>` for your system.

`launch_all_bots.py` starts the same main assistant. The legacy
`wake_word_detector.py` entrypoint also redirects to `main.py` so microphone
audio always passes through enrolled-voice verification.

---

## 📋 Requirements

| Requirement | Details |
| --- | --- |
| **OS** | Windows 10/11, macOS, or Linux |
| **Python** | 3.11 or 3.12 |
| **Microphone** | Required for voice interaction |
| **Voice API** | Gemini API key (required for real-time voice) |
| **Text AI** | Gemini, OpenAI, or Anthropic API key |

### AI Provider Setup

Use the **AI: ...** button in NALA's header to add provider keys and choose
which service handles text-based planning, coding, and analysis. Gemini remains
required for real-time voice and Gemini-specific visual features; OpenAI and
Anthropic are optional alternatives for supported text tasks. The keys are
stored locally in `config/api_keys.json`. Provider keys can also be supplied
with `GEMINI_API_KEY`, `OPENAI_API_KEY`, and `ANTHROPIC_API_KEY` environment
variables.

### Enrolled voice verification

To let the live assistant respond only to your enrolled voice, add a
**pyannoteAI** API key in the **AI** setup panel and choose **ENROLL MY VOICE**
above the conversation. Read naturally for 15 seconds in a quiet room, with no
other speakers. NALA keeps the derived voiceprint on this PC and sends each
detected speech turn to pyannoteAI for matching before forwarding a positive
match to Gemini. Unmatched speech and verification errors are blocked.

This cloud feature adds latency and can incur a 20-second minimum charge for
each successful identification, as well as a charge for creating a voiceprint.
pyannoteAI documents that uploaded audio can remain in temporary storage for
up to 48 hours; job results, including voiceprints, are retained for 24 hours.
Review the provider's [data retention](https://docs.pyannote.ai/data-retention)
and [billing](https://docs.pyannote.ai/administration/billing) details before
use. Use **CLEAR** beside the voice button to remove the locally stored profile.
Voice matching is not a guarantee against spoofing or mistaken matches.

If Gemini Live reports `API key not valid` (often close code `1007`), replace
the Gemini key in the AI setup overlay, which opens automatically after a Live
key rejection (or from the **AI** button). NALA and Vision stop retrying the
rejected credential and resume automatically after a different Gemini key is
saved. Clearly truncated Google keys are rejected during setup, but only
Google's service can confirm whether a key is active and authorized.

Weather reports use the keyless [Open-Meteo API](https://open-meteo.com/).
Open-Meteo's free API is for non-commercial use and its weather data is
licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/);
NALA includes attribution with each report. Review
[Open-Meteo's usage terms](https://open-meteo.com/en/terms) before using it
outside personal, non-commercial use.

Currency conversions use the no-key [Frankfurter API](https://frankfurter.dev/).
Its rates are reference rates, not live trading prices.

Air-quality reports use [OpenAQ](https://openaq.org/), which requires an API
key. Add it as `OPENAQ_API_KEY` or in NALA's AI setup panel. OpenAQ keys are
available from the [OpenAQ Explorer account page](https://explore.openaq.org/account).

City time lookups use the no-key [WorldTime API](https://www.timezone.io/docs/worldtimeapi),
with Open-Meteo Geocoding resolving a city to its time zone.

Public holiday lookups use [Nager.Date](https://date.nager.at/), a no-key API
covering public holidays in more than 90 countries. NALA can list upcoming
holidays or check a specific date; country names and two-letter ISO codes are
accepted.

Country facts use the no-key [World Bank API](https://datahelpdesk.worldbank.org/knowledgebase/topics/125589),
including country classifications and the latest available population figure.
NALA can also retrieve annual World Bank series for GDP, inflation,
unemployment, life expectancy, CO2 emissions, renewable energy, and population.
These are annual statistics, and the newest published year can lag the current
year.
Sunrise and sunset times use [Sunrise-Sunset.org](https://sunrise-sunset.org/api) with
Open-Meteo city geocoding, and are displayed in the city's local time.
Earthquake reports use the [USGS Earthquake API](https://earthquake.usgs.gov/fdsnws/event/1/);
they report recorded events only and do not predict earthquakes or provide
safety guarantees.

News reports can optionally use [GNews](https://gnews.io/). Create a key at
[GNews](https://gnews.io/register), then add it as `GNEWS_API_KEY` or in
NALA's AI setup panel. Without a GNews key, NALA continues to use
DuckDuckGo and Google News RSS.

---

## ⚠️ License

Personal and non-commercial use only.
Licensed under **[Creative Commons BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/)**.

---

## 👤 Connect with the Creator

Engineered by a developer building a real-world NALA-style assistant.
⭐ Star the repository to support the journey to NALA 100.

| Platform | Link |
| --- | --- |
| YouTube | [@FatihMakes](https://www.youtube.com/@FatihMakes) |
| Instagram | [@fatihmakes](https://www.instagram.com/fatihmakes) |
