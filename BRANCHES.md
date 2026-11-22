# Branch Guide

## Branches
| Branch | What it contains |
|---|---|
| `main` | V1 production code |
| `production-code-v2` | V2 production code (React frontend + anti-cheating). Live on Azure. Was `new-backend-frontend` |
| `feature/v2-1-improvements` | V2.1 improvements on top of `production-code-v2`: Avatar removed and replaced with Bot-based UI & audio-only TTS, staged & SAS direct video uploads, live LLM cost tracking, non-terminal proctoring, IST timestamps. |
| `anti-cheating-features` | Anti-cheating work. Same code as V2 |
| `react-frontend-v1` | V1 frontend converted to React. Uses the original (not refactored) backend. Was `arti-dev` |
| `refactored-code-v1` | Refactored V1 code (backend and the rest). No React frontend. Was `rakhi-dev` |

## Already cloned this repo? Do this once
Some branches were renamed or deleted. Open your project folder and run these steps. Skip any step for a branch you never had.

**Step 1: Update your list of branches**
```bash
git fetch --all --prune
```

**If you had `new-backend-frontend`:**
```bash
git branch -m new-backend-frontend production-code-v2
git branch -u origin/production-code-v2 production-code-v2
```

**If you had `arti-dev`:**
```bash
git branch -m arti-dev react-frontend-v1
git branch -u origin/react-frontend-v1 react-frontend-v1
```

**If you had `rakhi-dev`:**
```bash
git branch -m rakhi-dev refactored-code-v1
git branch -u origin/refactored-code-v1 refactored-code-v1
```

**If you had `Abhishek_Dev`, `Swayam` or `prompt_change` (these were deleted):**
```bash
git branch -d Abhishek_Dev Swayam prompt_change
```
If Git refuses, use `-D` instead. The work is safe in the tags below:
```bash
git branch -D Abhishek_Dev Swayam prompt_change
```

## Old work is saved in tags
Old commits are kept under tags named `archive/...` (see the Tags tab on GitHub).

**To bring one back:**
```bash
git checkout -b restore-branch archive/abhishek-dev
```

**Available tags:**
- `archive/abhishek-dev`
- `archive/swayam`
- `archive/prompt-change`
- `archive/anti-cheating-features`
