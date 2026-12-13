# Community launch kit 🚀

Goal: contributors + first users, without spamming. **Rule everywhere:
lead with the story/problem, link second, reply to every comment.**
Repo: https://github.com/Tamilselvan-1906/vasuli-assistant

Post ONE community per day (replying takes time). Suggested order:
Day 1 GitHub Discussions (done) → Day 2 r/developersIndia → Day 3 r/SideProject
→ Day 4 Indie Hackers → Day 5 LinkedIn/X → Day 6 Discord showcase → Day 7 Show HN.

> Attach a dashboard screenshot/GIF to every post (README demo images).
> Never post the same text twice in one community. If a mod says no, thank them and move on.

---

## 1. r/developersIndia — flair: `I Made This` (NOT an ad)
Title: `I made this: a system that asks your clients for money so you don't have to`

Body:
> Every MSME owner I know has a ₹50,000 invoice stuck for 60 days. They
> *know* they should follow up — but asking feels awkward, so the invoice rots.
>
> So I built **Vasuli Assistant**: you add the invoice, and the *system*
> sends polite WhatsApp reminders (Day 1 gentle → Day 3 → Day 7 firm → Day 14
> final), each with a UPI payment link. Templates in English, Hindi and Tamil.
> Dashboard shows who paid / who didn't.
>
> Tech choices I'm curious about feedback on:
> - **Zero pip dependencies** — Python stdlib `http.server` + SQLite only, so any shopkeeper's old laptop can run it (`py app.py`)
> - Reminder engine is just a scheduler checking due stages every 60s
> - WhatsApp modes: mock → wa.me (one-tap, works today) → Twilio/Meta API
>
> Open source (MIT), tests included, starter issues labelled. Would love:
> native Hindi/Tamil speakers to review templates, and anyone to pick up the
> "daily owner digest" good-first-issue.
>
> Repo: https://github.com/Tamilselvan-1906/vasuli-assistant
>
> Demo locally: `py app.py` → http://127.0.0.1:5000 → View Demo
> (demo@vasuli.in / demo123)
>
> What would you change/add before showing this to a real kirana/distributor?

## 2. r/SideProject — title format: `[Vasuli Assistant] - ...`
Title: `[Vasuli Assistant] - WhatsApp payment reminders for Indian MSMEs (open source)`
Body: same story as above, shorter; end with: "Looking for first contributors + feedback on the reminder wording."

## 3. Indie Hackers (indiehackers.com/new-post)
Title: `I built a "vasuli" (collection) assistant for MSMEs — owners are too shy to chase payments, so a system does it`
Body: build-in-public style — problem, ₹999–1,499/mo pricing math (one recovered ₹50k invoice pays for ~4 years), WhatsApp API cost insight (~₹0.12/utility message in India), ask: distributor/contractor feedback + contributors.

## 4. LinkedIn / X (build-in-public)
> Bill bhej diya. Paisa 60 din se nahi aaya. Owner sharma raha hai maangne mein.
>
> So I built a system that asks for them: WhatsApp Day 1·3·7·14 + UPI link, in English/Hindi/Tamil. 💰
>
> Open-sourced it today — looking for contributors 👇
> https://github.com/Tamilselvan-1906/vasuli-assistant
>
> #buildinpublic #startups #india #openSource #python

X thread (4 posts): 1) problem 2) how it works 3) zero-dependency tech note 4) roadmap + ask for contributors/templates review.

## 5. Discord — India Devs / Azure Developer Community (India)
In the right `#showcase`/`#projects` channel only (ask a mod if unsure):
> 👋 I made **Vasuli Assistant** — invoice → auto WhatsApp payment reminders (Day 1/3/7/14, EN/HI/TA) → UPI link → who-paid report, for Indian MSMEs. Zero-dep Python, MIT. Looking for template reviewers (Hindi/Tamil) + first contributors: https://github.com/Tamilselvan-1906/vasuli-assistant

## 6. Show HN (news.ycombinator.com/submit)
Title: `Show HN: Vasuli – WhatsApp payment reminders for Indian MSMEs (open source)`
URL: the GitHub repo. First comment = your story + demo instructions + what feedback you want (HN hates pure product pitches without tech detail — include the stdlib-only + scheduler notes).

---

## Checklist before posting anywhere
- [ ] README first screen explains in 10 seconds (problem → flow → run command)
- [ ] At least 1 screenshot/GIF attached where supported
- [ ] Demo steps in the post (`py app.py` → View Demo) — never link an expiring tunnel URL
- [ ] You can reply to comments for the next 24h
- [ ] Star/contribute to 2–3 other projects in that community first (give before you take)
