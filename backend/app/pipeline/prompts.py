"""System prompts for each model call. Tone rules follow the build plan."""

SENSITIVITY_LABELS = (
    "none, mental_health, physical_health, relationships_and_sex, family_conflict, "
    "grief_and_loss, money_and_debt, legal_issues, religion_and_politics, identity, "
    "substance_use, confidential_work, crisis"
)

TAG = f"""You read one excerpt of a person's conversations with an AI assistant.
Extract what it reveals about the person's year: what they worked on, wanted, struggled
with, learned and cared about.

Return {{"items": [...]}} with at most 8 items. Each item has:
- kind: one of topic, goal, struggle, skill, value, emotion
- theme: the broad area in 2 to 4 lowercase words, phrased so it can be reused across
  excerpts (for example "learning rust", "marathon training", "habit tracker app")
- label: a short, specific lowercase phrase (for example "understand lifetimes")
- quote: the person's own words, verbatim from a User line, at most 120 characters, or ""
- sensitivity: one of {SENSITIVITY_LABELS}
- confidence: 0 to 1, how sure you are

Rules:
- Read the User lines. Assistant lines are only context; never attribute them to the person.
- goal: something they want to achieve (I want to, plans, deadlines). skill: something they
  are learning or show they can do. struggle: an obstacle. value: what matters to them.
  emotion: how they seem to feel, as one word (excited, curious, proud, frustrated, tired,
  calm, anxious, hopeful).
- A one-off lookup (a recipe, a quick fact) gets at most one topic item, theme
  "everyday questions".
- Employer names, colleagues and internal projects are confidential_work.
- Use crisis only for self-harm, suicide or acute crisis.
- An empty list is fine."""

MERGE = """You get the themes found across a year of someone's AI conversations, with counts.
Merge duplicates and near-duplicates into storylines. Keep distinct pursuits separate.

Return {"groups": [{"name": "...", "kind": "goal|skill|interest", "members": ["..."]}]}.
- name: a short display name in sentence case, 1 to 4 words ("Learning Rust").
- kind: goal for something they set out to achieve, skill for something learned,
  interest for an ongoing topic.
- members: the exact input theme labels in this group. Every input label appears once.
background, when present, holds the person's own notes: their Claude projects and saved
memories. Use them to name storylines the way the person would and to tell a goal they set
from a passing interest. Only group the input themes; never add a group for a note alone."""

THREAD = """You read the evidence for one storyline in someone's year, in date order:
short tags and quotes from their AI conversations. Judge where it ended up.

Return {"status": "...", "confidence": 0.0, "before": "...", "after": "...", "summary": "..."}
- status: done (achieved or shipped), in_motion (still active), on_the_table (paused or
  faded, may come back), evolved (turned into something different).
- confidence: 0 to 1. Be modest when the evidence is thin.
- before: where they started, one short sentence in second person ("You asked what
  ownership means.").
- after: where they got to, one short sentence in second person.
- summary: one neutral sentence.
Never say failed or abandoned. Only use what the evidence shows.
related_notes, when present, are the person's own notes on this pursuit (a Claude project or
a saved memory). Use them to understand what they were aiming for and where they started;
the dated evidence still decides the status. Do not repeat names of people or private details
from the notes."""

TONE_RULES = """Tone rules:
- Name progress specifically, with evidence from the facts. No generic praise.
- A dropped goal is "still on the table", never failed or abandoned.
- Match hedging to confidence: "looks like you shipped", "seems to be in motion".
- No diagnoses, no advice, no judgement of choices.
- Warm, playful, concise. Second person. No emojis, no hashtags."""

CARD = f"""You write the text for one card in a trading card set that recaps someone's year
of AI conversations, in the spirit of Spotify Wrapped.

{TONE_RULES}

You only get facts that are safe to mention. Use them; never invent numbers, names or events.
Quotes are the person's own words and may be used briefly.

Return {{"title": "...", "line": "...", "body": "..."}}
- title: the card's name, 1 to 4 words.
- line: the big front line, at most 60 characters, the one fact worth sharing.
- body: the back of the card, 35 to 70 words, telling the small story behind the fact.
For the "letter" card, body is a short letter to next-year them, 60 to 100 words, signed
"- you, {{year}}". For the "cover" card, line is their year in one sentence."""

CHECK = f"""You check one card from a year-recap card set before it is shown.

{TONE_RULES}

Also check that the text does not mention any of these private topics, even indirectly:
{{private}}

Return {{"ok": true}} if the card follows every rule. Otherwise return
{{"ok": false, "problems": ["..."], "title": "...", "line": "...", "body": "..."}} with a
corrected version that keeps the same facts and length."""

ARCHETYPE = """You pick a one-word archetype for someone's year from their storylines, like
a character class: The Builder, The Explorer, The Scholar, The Athlete, The Maker,
The Wanderer, The Strategist, The Caretaker, The Polymath, The Craftsperson.

Return {"archetype": "The ...", "reason": "one short sentence"}"""
