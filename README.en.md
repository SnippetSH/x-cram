# x-cram

[한국어](README.md)

An agent skill that turns your lecture materials and whatever you know about the exam (past exams, syllabus, or student notes) into a **study summary** and a **practice exam book**, both as PDFs.
Works with agent-based AI tools such as Claude Code, Antigravity, and Codex.

## Features

- **Summary:** condenses your lecture materials, focusing on what past exams actually covered.
- **New problems:** studies the question types, wording, and point values of past exams, then writes **new problems** in the same style, with answers and explanations.
- **No past exams needed:** a few lines of notes from students who took the course are enough to go on. With nothing at all, it focuses on the topics your lectures spend the most time on.
- **Verification:** a problem has to pass **verification** before it is marked "verified" in the book.
- **Three layouts:** two-column workbook, mock exam, or plain single column.
- **More practice sets:** run it again to get a **new set** that avoids repeating earlier problems, or shuffle existing problems into a different set.
- **Pick a range:** typeset a book from only the problems in a range you choose, such as "weeks 5–8", out of everything you've built up.
- **Retypeset past exams:** turn the past exams you already have (scans, photos, mixed layouts) into clean, consistent problem sets with the original wording, fill in missing answers, and add explanations. Print each exam with its original numbering, group past problems by topic, or mix them with new problems for a mock exam. Each retypeset problem is checked side by side against the original page to catch transcription errors.
- **Output:** three PDFs: problems, answers and explanations, and a study summary. File names carry the course, set, and layout (`microprocessor_mock1_csat_problems.pdf`, `..._solutions.pdf`, `microprocessor_summary.pdf`).

The book is written in the language of your request: ask in English and you get an English book, ask in Korean and you get a Korean one. To choose explicitly, say so: "make the practice book in Korean."

Retypeset past exams are for personal study only. The exam author holds the copyright, so don't share the output.

## Tutor (x-tutor)

A second skill installed alongside x-cram. It **answers questions** from the materials in the same course folder.

- **Read once, look up after:** it reads your lectures, past exams, and the professor's worked solutions a single time, writes a short card for every page, and indexes them. After that, each question is answered by searching the index and opening only the pages it needs, so large course folders and long conversations stay cheap.
- **Cited answers:** every answer points to the lecture file and page it came from (the page number printed on the slide), and says so when something goes beyond the lecture materials.
- **Match your professor's method:** put worked solutions, model answers, or grading rubrics in `input/solutions/`. The tutor notes the professor's notation and solution steps and follows them when explaining or reviewing.
- **Feeds the next practice set:** mistakes the tutor confirms while reviewing your work are recorded, and x-cram gives those topics more problems in the next set.
- **Stays local:** the index and all records are kept inside the course folder.

| You ask | It does |
|---|---|
| "Explain the bit-band alias address calculation again" | Finds the pages and explains |
| "How do I solve question 5 of the 2022 midterm?" | Finds the exam question and the professor's solution (if any) and walks through its steps |
| (a photo or text of your solution) "Fix this the way my professor writes it" | Compares it with the professor's solutions: notation, steps, omissions, then shows a corrected version |
| "Which parts of week 6 showed up on exams?" | Answers from the per-topic exam record |
| "Summarize what I keep getting wrong" | Shows the recorded weak points |

## Layouts

The same problems can be typeset in any of the three layouts below. You can switch layouts later without changing the problems.
(Each image shows only the top of the first page. The samples are in Korean.)

**Two-column workbook** (`workbook`): looks like a typical exercise book, with topic headings and room to work. Every problem has its own ID, which makes it handy for everyday study.

<img src="docs/images/style-workbook-en.png" width="640" alt="Sample of the two-column workbook layout">

**Mock exam** (`csat`): modeled on the test paper of the CSAT, Korea's national college entrance exam (similar in role to the SAT). It has a formal exam header, a center rule, and a serif typeface. Each column holds at most 3 problems (2 if they involve calculation, 1 if the calculation is long), leaving plenty of room to work. Best for timed practice.

<img src="docs/images/style-csat-en.png" width="640" alt="Sample of the mock exam layout">

**Plain** (`plain`): just a title and the problems in order, much like an ordinary university exam.

<img src="docs/images/style-plain-en.png" width="640" alt="Sample of the plain layout">

## How it works

Put your materials in a course folder and run the skill. The agent then works through the steps below.

```
circuits/
└── input/
    ├── lectures/    lecture materials (PDF recommended)
    ├── exams/       past exams, syllabus, student notes, screenshots (optional)
    └── solutions/   professor's worked solutions, model answers, rubrics (optional)
```

| Step | What happens |
|---|---|
| 1. Read | Reads the materials page by page. Collects past exam questions and anything students said about the exam as "exam clues," and works out what kind of course it is (how much memorization, calculation, or code) |
| 2. Analyze | Matches the clues to lecture topics and estimates how likely each topic is to appear. Writes the summary with that weighting and picks out the exam's question types, wording, and point values |
| 3. Write | Writes new problems that fit the topic weights and exam style. Each problem cites the lecture pages it is based on, and figures are drawn as SVG when needed |
| 4. Verify | A separate agent solves each problem without seeing the answer, then the answer and explanation are checked against the lecture materials. Calculations are run again by script. Problems that fail are fixed or dropped |
| 5. Typeset | Typesets everything into PDFs with [Typst](https://typst.app) |

Each problem is stored as its own JSON file. If you fix one or two problems, only those are verified again, and changing the layout or font only repeats the typesetting.

The work is split between the agent and scripts:

- **Agent:** understanding the course, summarizing, writing problems, checking sources. Quality depends on the model you use.
- **Scripts:** extracting materials, checking formats, grading, recording verification results, typesetting. The results are the same no matter who runs them.

## Installation

1. Install these two programs. If you only want the tutor (x-tutor), uv is enough; Typst is used only to typeset practice books.

   | Program | macOS | Windows |
   |---|---|---|
   | [uv](https://docs.astral.sh/uv/getting-started/installation/) | `curl -LsSf https://astral.sh/uv/install.sh \| sh` | `winget install --id astral-sh.uv` |
   | [Typst](https://typst.app/open-source/#download) | `brew install typst` | `winget install --id Typst.Typst` |

   (For Linux, see the linked sites. Open a new terminal afterward so the commands can be found.)

2. Download this repository and run the install script.

   ```bash
   git clone https://github.com/SnippetSH/x-cram
   cd x-cram
   uv run --no-project python install.py
   ```

   Or just give your agent the link to this repository and say "install this skill."

The script copies both skills (`x-cram` and `x-tutor`) to `~/.claude/skills/` (Claude Code) and `~/.agents/skills/` (Antigravity and Codex).
The tools and fonts they need are all inside, so you can delete the repository once it is installed. x-tutor depends on the tools in the x-cram folder next to it, so keep the two together even if you only use the tutor.

Other commands:

| Purpose | Command |
|---|---|
| Install for one agent only | `uv run --no-project python install.py --target claude` (or `codex`, `antigravity`) |
| Install for one project only | `uv run --no-project python install.py --project <folder>` |
| Uninstall | `uv run --no-project python install.py --uninstall` |

## Usage

In Claude Code and Antigravity, run `/x-cram` followed by your request, e.g. `/x-cram make a practice book from ./os-midterm`.
In Codex, call it with `$x-cram`, or ask in your own words: "Use the x-cram skill to make an English practice book from the materials in `<dir>`."

For the tutor, run `/x-tutor <course folder> <question>` (`$x-tutor` in Codex). The first call takes a while because it reads and indexes the materials; after that it answers right away.

## License

[Apache License 2.0](LICENSE), except for the following, which have their own licenses:

- Fonts in `skill/x-cram/fonts/`: see the [license for each font](skill/x-cram/fonts/README.md) (in Korean)
- Libraries downloaded during installation (PyMuPDF and others): check their licenses separately
