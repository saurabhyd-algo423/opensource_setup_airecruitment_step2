# Branch Guide

## Branches
| Branch | What it contains |
|---|---|
| `main` | V1 production code |
| `new-backend-frontend` | V2 production code (React frontend + anti-cheating). Live on Azure |
| `anti-cheating-features` | Anti-cheating work. Same code as V2 |
| `react-frontend-v1` | V1 frontend converted to React. Uses the original (not refactored) backend. Was `arti-dev` |
| `refactored-code-v1` | Refactored V1 code (backend only). No React frontend. Was `rakhi-dev` |

## Already cloned this repo? Do this once
Some branches were renamed or deleted. In your project folder, run:

git fetch --all --prune

If you had `arti-dev`:
git branch -m arti-dev react-frontend-v1
git branch -u origin/react-frontend-v1 react-frontend-v1

If you had `rakhi-dev`:
git branch -m rakhi-dev refactored-code-v1
git branch -u origin/refactored-code-v1 refactored-code-v1

If you had `Abhishek_Dev`, `Swayam` or `prompt_change` (deleted):
git branch -d Abhishek_Dev Swayam prompt_change
If Git refuses, use `-D`. The work is safe in the tags below.

Skip any line for a branch you never had.

## Old work is saved in tags
Old commits are kept under tags named `archive/...` (see the Tags tab).
To bring one back:
git checkout -b restore-branch archive/abhishek-dev
