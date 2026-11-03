"""Generates synthetic corpus of 32 realistic notes for P4 retrieval evaluation."""

from pathlib import Path

NOTES = {
    # Dated journal entries
    "journal/2026-10-15.md": """# Daily Journal - 2026-10-15
## Morning Run
Completed 5km morning run at 6:30 AM in 27 minutes. Weather was crisp and clear.

## Project Apollo
Kicked off Project Apollo architecture discussions. Core goal is zero-latency local audio loop.
Evaluated Whisper vs alternatives. Chose Faster-Whisper with CTranslate2.
""",
    "journal/2026-10-16.md": """# Daily Journal - 2026-10-16
## Dentist Appointment
Dr. Smith confirmed routine cleaning is fine. Next checkup scheduled for April 2027.
Cost was $150 paid out of pocket.
""",
    "journal/2026-10-18.md": """# Daily Journal - 2026-10-18
## Deep Learning Study
Read paper on modern streaming TTS models. Kokoro-82M stands out for its high audio fidelity
and minimal VRAM footprint (~350MB).
""",
    "journal/2026-10-20.md": """# Daily Journal - 2026-10-20
## Workout Log
Upper body strength training:
- Bench press: 3 sets of 8 reps at 80kg
- Pull-ups: 4 sets of 10 bodyweight
- Shoulder press: 3 sets of 10 at 22kg dumbbells
Felt strong, good recovery.
""",
    "journal/2026-10-22.md": """# Daily Journal - 2026-10-22
## Grocery Shopping
Bought organic Colombian coffee beans, oat milk, avocados, and dark chocolate from Trader Joe's.
Total spend: $48.20.
""",
    "journal/2026-10-25.md": """# Daily Journal - 2026-10-25
## Tokyo Vacation Planning
Reviewed flights for Tokyo trip in March 2027.
Preferred hotels: Park Hotel Tokyo in Shiodome or Hotel Gracery in Shinjuku.
Must visit: Akihabara tech stores, TeamLab Planets, and Mt Fuji day trip.
""",
    "journal/2026-10-27.md": """# Daily Journal - 2026-10-27
## Car Maintenance
Took the Honda Civic for annual service at Downtown Auto.
Replaced engine oil (0W-20), cabin air filter, and rotated all four tires. Mileage: 42,150 miles.
""",
    "journal/2026-10-29.md": """# Daily Journal - 2026-10-29
## Book Notes: Atomic Habits
James Clear highlights that you do not rise to the level of your goals, you fall to the level of your systems.
Focus on identity-based habits rather than outcome-based targets.
""",
    "journal/2026-10-31.md": """# Daily Journal - 2026-10-31
## Halloween Evening
Handed out candies to neighborhood kids. Total 45 visitors.
Finished reading sci-fi novel 'Project Hail Mary' by Andy Weir. Incredible ending.
""",
    "journal/2026-11-01.md": """# Daily Journal - 2026-11-01
## Sprint Planning
Planned Q4 deliverables for Korvus assistant.
Key objectives:
1. Rock-solid tool calling and path sandboxing
2. Persistent APScheduler SQLite reminders
3. Local hybrid note search with SQLite FTS5
""",
    "journal/2026-11-02.md": """# Daily Journal - 2026-11-02
## Hardware Setup & GPU Acceleration
Configured CUDA 12 support on the NVIDIA GeForce RTX 5060 Laptop GPU.
Installed nvidia-cublas-cu12 and nvidia-cudnn-cu12 to resolve cublas64_12.dll missing error.
Faster-Whisper STT now transcribes in 120ms with float16 precision.
""",
    "journal/2026-11-03.md": """# Daily Journal - 2026-11-03
## Memory Architecture Review
Finalized memory v1 architecture using custom SQLite store for facts, rolling summaries,
and hybrid vector + keyword note search. Evaluated Letta trade-offs.
""",
    # Project specs and technical docs
    "projects/audio_pipeline.md": """# Audio Pipeline Specification
The audio loop processes microphone input via PyAudio or sounddevice at 16000 Hz, 16-bit mono.
Voice Activity Detection uses WebRTC VAD and energy thresholding with a 30ms frame size.
Push-to-talk registers global hotkey Ctrl+Alt+Space using Windows ctypes API.
""",
    "projects/security_model.md": """# Security Model & Permissions
Tools are divided into three risk tiers:
- Safe: Echo, GetTime, JournalRead, SearchNotes (runs automatically)
- Confirm: WriteFile, OpenApp (requires interactive user approval)
- Dangerous: Arbitrary shell execution (disabled by default)
PathSandbox restricts file operations strictly to allowed directories.
""",
    "projects/proxy_configuration.md": """# Local Heavy LLM Proxy
The heavy reasoning tier connects to local proxy at http://127.0.0.1:9655 using model deepseek-reasoner.
No API key is required for local proxy calls.
Fast tier connects to Groq API using model openai/gpt-oss-120b.
""",
    "projects/scheduler_design.md": """# Persistent Scheduler Design
Uses APScheduler with SQLAlchemyJobStore backed by SQLite at ~/.architect/jobs.sqlite.
Jobs are executed via module-level runner function _reminder_job_runner.
Windows desktop notifications dispatched via PowerShell BurntToast or balloon fallback.
""",
    "knowledge/python_tricks.md": """# Modern Python Performance Tips
1. Use dataclasses with slots=True to reduce memory overhead and speed up attribute access.
2. In SQLite on Windows, enable PRAGMA journal_mode=WAL for high-concurrency read/write.
3. For small batch vector search (<10,000 items), NumPy vector dot product outperforms bloated vector databases.
""",
    "knowledge/cooking_recipes.md": """# Authentic Spaghetti Carbonara
Ingredients:
- 400g spaghetti
- 200g Guanciale (cured pork jowl)
- 4 fresh large egg yolks + 1 whole egg
- 100g freshly grated Pecorino Romano cheese
- Freshly cracked black pepper
Note: Never add heavy cream or garlic to authentic Roman carbonara.
""",
    "knowledge/coffee_brewing.md": """# V60 Pourover Recipe
- Ratio: 1:16 (15g medium-fine coffee to 240g water)
- Water temperature: 93 degrees Celsius
- Bloom: 45g water for 45 seconds
- Main pour: steady spiral pour up to 240g, finish drawdown at 2:30.
""",
    "knowledge/home_network.md": """# Home Lab Network Setup
Router IP: 192.168.1.1 (OPNsense firewall).
Subnets:
- LAN: 192.168.1.0/24
- IoT: 192.168.10.0/24 (isolated VLAN 10)
- Guest: 192.168.20.0/24 (VLAN 20)
NAS server runs TrueNAS SCALE at 192.168.1.50 with 4x4TB RAID-Z2.
""",
    "people/family_birthdays.md": """# Family Birthdays and Anniversaries
- Mom: May 14th (likes gardening and Earl Grey tea)
- Dad: August 22nd (loves woodworking tools and historical books)
- Sister Sarah: November 18th (plays cello, prefers gift cards)
- Brother David: January 5th (software engineer, avid climber)
""",
    "people/colleagues.md": """# Key Work Contacts
- Alex Chen: Principal Architect, leads core infrastructure and distributed systems.
- Maria Garcia: Lead Product Designer, focused on voice UX and accessibility.
- Vikram Patel: Engineering Manager, runs weekly 1-on-1s on Thursdays at 2 PM.
""",
    "finances/tax_records_2025.md": """# 2025 Tax Return Summary
Filed federal and state taxes on March 28, 2026.
Total W-2 income: $145,000.
Retirement contributions: Maxed 401k at $23,000 and Backdoor Roth IRA at $7,000.
Refund received: $1,240.
""",
    "finances/investment_strategy.md": """# Investment Portfolio Allocation
Asset allocation strategy:
- 70% Global Equities (Vanguard Total World Stock ETF - VT)
- 20% US Large Cap Growth (Vanguard S&P 500 - VOO)
- 10% Cash equivalents and short-term Treasuries for emergency fund (6 months expenses).
Rebalance annually in December.
""",
    "health/annual_physical_2026.md": """# Annual Physical Exam - June 2026
Doctor: Dr. Emily Watson at Metro Health Clinic.
Results:
- Blood pressure: 118/76 mmHg (optimal)
- Resting heart rate: 58 bpm
- Total cholesterol: 175 mg/dL (HDL: 58, LDL: 102)
- Fasting blood glucose: 88 mg/dL
Recommendation: maintain current cardiovascular routine and Vitamin D3 supplementation.
""",
    "health/allergies_and_medications.md": """# Allergies & Medical Information
- Allergies: Mild seasonal pollen allergy; allergic to penicillin (causes hives).
- Current supplements: Vitamin D3 (2000 IU daily), Omega-3 Fish Oil (1000mg EPA/DHA).
- Blood type: O positive.
""",
    "travel/packing_checklist.md": """# International Travel Packing List
Essential documents:
- Passport (must have >= 6 months validity)
- International driving permit
- Backup credit cards (stored in separate luggage)
Electronics:
- Universal travel adapter with USB-C PD 65W
- Noise-cancelling headphones
- 10,000mAh portable power bank
""",
    "travel/favorite_places.md": """# Favorite Travel Destinations
1. Kyoto, Japan: Peaceful bamboo groves of Arashiyama and morning temple walks.
2. Dolomites, Italy: Hiking around Tre Cime di Lavaredo and Seceda.
3. Vancouver, Canada: Perfect blend of modern city and Pacific Northwest nature.
""",
    "garden/planting_guide.md": """# Backyard Garden Notes
Planted varieties:
- Heirloom tomatoes (Cherokee Purple and Brandywine)
- Genovese basil planted alongside tomatoes to deter pests
- Meyer lemon tree in large ceramic pot, fertilize with citrus mix in spring
""",
    "books/reading_list_2026.md": """# 2026 Completed Books
1. 'Designing Data-Intensive Applications' by Martin Kleppmann (Rating: 5/5)
2. 'Thinking, Fast and Slow' by Daniel Kahneman (Rating: 4.5/5)
3. 'Project Hail Mary' by Andy Weir (Rating: 5/5)
Currently reading: 'Chip War' by Chris Miller.
""",
    "ideas/future_projects.md": """# Future Project Brainstorming
- Idea 1: Local-first ambient sound classifier for doorbells and alarms.
- Idea 2: Smart e-ink dashboard for desk showing daily schedule and weather.
- Idea 3: Offline speech translation companion running entirely on Raspberry Pi 5.
""",
    "ideas/home_automation.md": """# Home Automation Wishlist
- Integrate Zigbee temperature sensors in every bedroom.
- Automated motorized roller shades triggered by sunrise and sunset.
- Presence detection using mmWave radar sensors instead of PIR motion sensors.
""",
}


def main():
    root = Path(__file__).resolve().parent.parent / "tests" / "eval" / "notes_corpus"
    root.mkdir(parents=True, exist_ok=True)
    count = 0
    for rel_path, content in NOTES.items():
        p = root / rel_path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content.strip(), encoding="utf-8")
        count += 1
    print(f"Generated {count} synthetic notes in {root}")


if __name__ == "__main__":
    main()

