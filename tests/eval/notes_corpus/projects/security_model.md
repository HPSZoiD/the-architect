# Security Model & Permissions
Tools are divided into three risk tiers:
- Safe: Echo, GetTime, JournalRead, SearchNotes (runs automatically)
- Confirm: WriteFile, OpenApp (requires interactive user approval)
- Dangerous: Arbitrary shell execution (disabled by default)
PathSandbox restricts file operations strictly to allowed directories.