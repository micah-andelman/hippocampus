"""A made-up person's memory folder, so you can try Hippocampus (and take screenshots) without real data.

Everything here is fictional. Dates are written relative to today so the timeline always looks alive.
"""
import json
import os
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from .config import Paths, private_dir
from .store import render

SECTIONS = ["Who Sam is", "How to work with Sam", "Tools and setup", "Learning", "Projects", "Balcony hackathon"]

# (file name, title, section, type, days ago, description, body)
MEMORIES = [
    ("sam-background", "Background", 0, "user", 12,
     "Sam Rivera: marine biology grad student who builds sensors and small web tools on the side",
     "Sam is a second-year marine biology grad student. Comfortable in Python and R, newer to electronics and web front ends. Builds things to use them, not to show them. See [[career-direction]] and [[weekly-rhythm]]."),
    ("career-direction", "Career direction", 0, "user", 20,
     "Wants field-instrument work after the degree, not pure software",
     "Sam wants to design field instruments for ocean research. Software is a means: favour projects that end in a working device. Related: [[tide-pool-logger]], [[sam-background]]."),
    ("weekly-rhythm", "Weekly rhythm", 0, "user", 9,
     "Lab Tue to Thu, field days some Fridays, project time on weekends",
     "Lab days are Tuesday to Thursday. Some Fridays are field days with no signal. Side projects happen on weekend mornings; keep weekday asks small. See [[field-season]]."),
    ("field-season", "Field season", 0, "project", 34,
     "Field season runs March to June; hardware has to be boxed and tested by late February",
     "The next field season runs March to June. Anything going in the water must be sealed and bench-tested by late February. Drives the schedule for [[tide-pool-logger]] and [[buoy-telemetry]]."),
    ("budget-limits", "Budget limits", 0, "user", 48,
     "Personal projects stay under about 60 dollars a month; lab purchases need a quote",
     "Personal builds: about 60 dollars a month. Lab purchases need a written quote for the advisor. Check [[parts-drawer]] before suggesting anything new."),
    ("parts-drawer", "Parts drawer", 0, "reference", 15,
     "What Sam already owns: two ESP32 boards, a Pi Zero, temperature and salinity probes, a soldering station",
     "On hand: 2 ESP32 dev boards, 1 Raspberry Pi Zero 2, 3 waterproof temperature probes, 1 conductivity probe, a 12 V pump, a soldering station and a multimeter. No 3D printer. Related: [[budget-limits]]."),

    ("short-answers", "Short answers first", 1, "feedback", 6,
     "Lead with the answer in two or three lines, details after",
     "Sam reads replies on a phone between tanks. Put the answer first, then the reasoning.\n\n**Why:** long preambles got skipped and a warning was missed.\n**How to apply:** conclusion, then at most a short list. See [[warn-before-risky]]."),
    ("warn-before-risky", "Warn before anything risky", 1, "feedback", 11,
     "Flag anything that can damage hardware or delete data before doing it",
     "Before a step that can fry a board, flood a housing or delete files, say so plainly and wait.\n\n**Why:** a probe was wired to 5 V on a 3.3 V pin after an unflagged suggestion.\n**How to apply:** one clear warning line, then the step. Related: [[check-the-datasheet]]."),
    ("check-the-datasheet", "Check the datasheet", 1, "feedback", 27,
     "Look up pinouts and voltage limits instead of answering from memory",
     "Pin numbers and voltage limits come from the datasheet, with the page cited.\n\n**Why:** two parts in [[parts-drawer]] are clones with different pinouts.\n**How to apply:** find the document first; say so when it cannot be found."),
    ("no-new-dependencies", "No surprise dependencies", 1, "feedback", 19,
     "Ask before adding a library; the field laptop is often offline",
     "Do not add a package without asking. The field laptop is offline for days, so everything must install from the local cache. Applies to [[lab-data-pipeline]] most of all."),
    ("plain-commit-messages", "Plain commit messages", 1, "feedback", 41,
     "Commit messages say what changed and why, in one or two sentences",
     "Short, plain commit messages. No tags or emoji. The lab reads the history when writing methods sections. See [[lab-data-pipeline]]."),
    ("explain-electronics", "Explain electronics from zero", 1, "feedback", 23,
     "Electronics is new: name the part, what it does, and what happens if it is wrong",
     "Sam codes well but is new to circuits. For each connection say what it is for and what goes wrong if it is skipped. Related: [[learning-kicad]], [[warn-before-risky]]."),
    ("units-always", "Always state units", 1, "feedback", 8,
     "Every number carries its unit; salinity in PSU, temperature in Celsius",
     "Give units on every number. Salinity in PSU, temperature in Celsius, depth in metres. A unitless table cost a week in [[salinity-calibration]]."),

    ("laptop-setup", "Laptop setup", 2, "reference", 30,
     "Linux laptop, Python 3.12 through uv, R 4.4; field laptop is an older ThinkPad",
     "Main machine: Linux, Python 3.12 managed with uv, R 4.4. Field machine: an older ThinkPad, offline most of the time. See [[no-new-dependencies]]."),
    ("flashing-boards", "Flashing the boards", 2, "reference", 16,
     "Hold BOOT while plugging in the clone ESP32; the port shows up as ttyUSB0",
     "The clone ESP32 only enters flash mode with BOOT held during plug-in. Port is /dev/ttyUSB0. The genuine board needs nothing special. Used by [[tide-pool-logger]]."),
    ("lab-server", "Lab server", 2, "reference", 95,
     "Shared lab server holds raw data; read-only for students, nightly backup",
     "Raw data lives on the shared lab server, read-only for students. Processed files go in a personal folder that is backed up nightly. Source for [[lab-data-pipeline]]."),
    ("plot-style", "Plot style", 2, "feedback", 52,
     "Figures use the lab's colour-blind-safe palette and no chart junk",
     "Use the lab's colour-blind-safe palette, direct labels over legends, and no gridlines unless they carry meaning. Applies to [[thesis-figures]]."),
    ("backup-routine", "Backup routine", 2, "reference", 62,
     "Sunday night: laptop to the external drive, drive stays in the lab drawer",
     "Backups run Sunday night to an external drive that lives in the lab drawer. Never the only copy on the field laptop. See [[lab-server]]."),

    ("learning-kicad", "Learning KiCad", 3, "project", 13,
     "Working through a KiCad course to design a carrier board for the logger",
     "Sam is two-thirds through a KiCad course. Goal: a carrier board for [[tide-pool-logger]] by the end of the month. Teach with [[explain-electronics]]."),
    ("stats-refresher", "Statistics refresher", 3, "project", 37,
     "Reviewing mixed-effects models for the thesis analysis",
     "Reviewing mixed-effects models before the thesis analysis. Prefers worked examples on the real data over textbook cases. Feeds [[thesis-figures]]."),
    ("scuba-cert", "Dive certification", 3, "project", 71,
     "Scientific diver certification: pool sessions done, two open-water dives left",
     "Pool sessions are complete. Two open-water dives remain, weather permitting. Needed before [[field-season]]."),
    ("reading-list", "Reading list", 3, "reference", 26,
     "Papers Sam wants summarised: sensor drift, biofouling, low-power logging",
     "Standing request: summarise new papers on sensor drift, biofouling and low-power logging. Three lines each, with the unit of every figure ([[units-always]])."),

    ("tide-pool-logger", "Tide pool logger", 4, "project", 3,
     "ESP32 logger for temperature and salinity in tide pools; bench version works, housing next",
     "A battery logger that records temperature and salinity every ten minutes. The bench version works on [[parts-drawer]] parts. Next: a sealed housing and the carrier board from [[learning-kicad]]. Deadline set by [[field-season]]. Calibration notes in [[salinity-calibration]]."),
    ("salinity-calibration", "Salinity calibration", 4, "project", 10,
     "Three-point calibration against lab standards; drift of 0.3 PSU per week still unexplained",
     "The conductivity probe is calibrated at three points against lab standards. It drifts about 0.3 PSU per week and the cause is not known yet. Part of [[tide-pool-logger]]. Remember [[units-always]]."),
    ("buoy-telemetry", "Buoy telemetry", 4, "project", 22,
     "Idea stage: send logger readings from a buoy over LoRa to shore",
     "Early idea: a buoy relays readings over LoRa to a shore station. Not started. Depends on [[tide-pool-logger]] working first and on [[budget-limits]]."),
    ("lab-data-pipeline", "Lab data pipeline", 4, "project", 5,
     "Python scripts that clean raw sensor files into one tidy table per deployment",
     "Scripts turn raw sensor files from [[lab-server]] into one tidy table per deployment. Tests cover the parser. Rules: [[no-new-dependencies]], [[plain-commit-messages]]."),
    ("thesis-figures", "Thesis figures", 4, "project", 17,
     "Six figures planned; two drafted, both need the lab palette",
     "Six figures are planned for the thesis. Two are drafted and need restyling per [[plot-style]]. Analysis depends on [[stats-refresher]] and data from [[lab-data-pipeline]]."),
    ("aquarium-monitor", "Aquarium monitor", 4, "project", 58,
     "Home aquarium temperature alert on the Pi Zero; running since last year",
     "A Pi Zero watches the home aquarium and texts when the temperature leaves its range. Stable for months. It was the practice run for [[tide-pool-logger]]."),
    ("lab-website", "Lab website refresh", 4, "project", 44,
     "Volunteered to refresh the lab's static site; content is waiting on the advisor",
     "Sam volunteered to refresh the lab website, a static site. Layout is done; text is waiting on the advisor. Low priority next to [[field-season]]."),
    ("seminar-talk", "Seminar talk", 4, "project", 2,
     "Twenty-minute department talk on the logger; slides half done",
     "A twenty-minute department seminar about [[tide-pool-logger]]. Slides are half done. Wants one live demo and the drift plot from [[salinity-calibration]]."),
    ("grant-budget", "Small grant budget", 4, "project", 29,
     "Student grant application for six loggers; budget table drafted",
     "A student grant would pay for six loggers. The budget table is drafted from [[parts-drawer]] prices and must respect [[budget-limits]]."),

    ("hackathon-plan", "Hackathon plan", 5, "project", 120,
     "Weekend hackathon: a balcony weather station that posts to a shared map",
     "A weekend hackathon project with two friends: a balcony weather station that posts to a shared map. Finished and shelved. See [[hackathon-lessons]]."),
    ("hackathon-lessons", "Hackathon lessons", 5, "feedback", 118,
     "What went wrong: no power budget, and the demo depended on venue Wi-Fi",
     "Two lessons: do a power budget before choosing a battery, and never let a demo depend on venue Wi-Fi. Both now apply to [[tide-pool-logger]] and [[seminar-talk]]."),
    ("hackathon-teammates", "Hackathon teammates", 5, "reference", 121,
     "Two friends from the dive club; one does firmware, one does maps",
     "Teammates were two friends from the dive club: one strong in firmware, one in web maps. Happy to be asked again. From [[hackathon-plan]]."),
]

INBOX = [
    ("prefers-metric-fasteners", "Sam asked for M3 hardware twice; probably prefers metric fasteners", "user",
     "Sam has asked for M3 screws and standoffs in two sessions and passed over the imperial options.",
     "Inferred from two sessions, not stated outright"),
    ("tide-pool-logger", "ESP32 logger for tide pools; housing printed at the makerspace, pressure test next", "project",
     "A battery logger that records temperature and salinity every ten minutes. The housing was printed at the campus makerspace. Next: a pressure test in the dive pool. Deadline set by [[field-season]]. Calibration notes in [[salinity-calibration]].",
     "Session capture: the housing is done"),
]

SESSIONS = [
    ("Logger housing options", "tide-pool-logger", 3, [
        ("user", "what are my options for a waterproof housing for the logger without a 3d printer"),
        ("assistant", "Three options: a PVC pipe with glued end caps and a cable gland, an off-the-shelf dive-light canister, or the makerspace printer. PVC is the cheapest and the easiest to pressure test."),
        ("user", "pvc sounds good, what size for the esp32 and battery"),
        ("assistant", "Two-inch pipe fits the board and an 18650 cell side by side. Warning before you glue: test the seal empty in a bucket first, because a leak will destroy the board."),
    ]),
    ("Salinity drift investigation", "tide-pool-logger", 10, [
        ("user", "the conductivity probe drifts about 0.3 PSU a week, any idea why"),
        ("assistant", "Most likely biofouling on the electrodes or temperature compensation left off. Check whether the drift tracks water temperature; if it does, it is compensation."),
    ]),
    ("Tidy table for deployment files", "lab-data-pipeline", 5, [
        ("user", "write the parser for the raw sensor files, one tidy table per deployment, no new libraries"),
        ("assistant", "Done with the standard library only. Each row is one reading with its unit in the column name, and the tests cover the three file layouts on the lab server."),
    ]),
    ("Seminar slide outline", "seminar-talk", 2, [
        ("user", "outline a 20 minute talk on the logger for the department seminar"),
        ("assistant", "Five parts: the question, why tide pools are hard to measure, the logger, the drift problem, what is next. Keep the live demo offline so it cannot fail on the room's Wi-Fi."),
    ]),
]

DEMO_SKILLS = [
    ("plot-tide-data", "Plot a week of tide pool logger readings and flag drift. Use when Sam asks for a graph of an export."),
    ("grant-budget", "Turn a list of parts and hours into a grant budget table."),
    ("field-checklist", "Make the packing and safety checklist for a day in the field: tide times, batteries, spare probes, who to call."),
    ("paper-digest", "Find recent papers on a topic and write a short summary of each for the Monday lab meeting."),
    ("lab-reply", "Draft a reply to a lab email in Sam's voice: short, friendly, with one clear ask."),
]
DEMO_PLUGINS = {
    "paper-tools": [
        ("find-papers", "Search for recent papers on a topic and give a short summary of each, with its limits."),
        ("cite-check", "Check that every citation in a draft exists and says what the draft claims. Works on Word files and LaTeX."),
        ("figure-style", "Restyle a figure to a journal's rules: fonts, colours that print, axis labels with units."),
    ],
    "firmware-kit": [
        ("build-check", "Build the firmware and report warnings, memory use and anything that grew since last time."),
        ("power-budget", "Work out battery life from a parts list and a sleep schedule."),
        ("serial-log", "Read a serial log and explain the first thing that went wrong."),
    ],
}
# what Claude Code would write into a chat about the skills that are not files
DEMO_OFFERED = {
    "claude_ai_Tide_Tables:tide-window": "Find the low tides in daylight for a place and a week, for planning field days.",
    "claude_ai_Tide_Tables:station-lookup": "Find the nearest tide station and how far its times are off.",
    "claude_ai_Slide_Maker:make-slides": "Turn an outline into a slide deck with speaker notes.",
    "simplify": "Review the changed code for reuse and simpler ways to do the same, then fix what it finds.",
    "security-review": "Review the changes on this branch for security problems.",
    "init": "Write a CLAUDE.md that describes the project.",
}
DEMO_USES = [("plot-tide-data", "user", 3), ("plot-tide-data", "user", 10), ("plot-tide-data", "assistant", 17), ("grant-budget", "user", 21),
             ("paper-tools:find-papers", "user", 5), ("paper-tools:find-papers", "assistant", 12), ("firmware-kit:build-check", "assistant", 3),
             ("firmware-kit:build-check", "user", 8), ("firmware-kit:build-check", "user", 15), ("claude_ai_Tide_Tables:tide-window", "assistant", 5),
             ("simplify", "user", 12)]
DEMO_REPEATS = [
    ("Clean and plot a logger data export", "Load a CSV from the logger, fix timestamps and plot it.", 7, "open"),
    ("Summarise new papers on a topic", "Find recent papers and give a short summary of each.", 5, "open"),
    ("Draft a reply to a lab email", "Write a short reply in the user's voice.", 4, "open"),
    ("Check the logger firmware builds", "Build the firmware and report warnings.", 3, "skill"),
    ("Outline a talk", "Outline a seminar talk with timings.", 2, "open"),
]
DEMO_EXAMPLES = {
    "Clean and plot a logger data export": ["plot this week's logger csv, the clock reset on tuesday",
                                            "can you clean up pool 3's export and graph temperature"],
    "Summarise new papers on a topic": ["anything new on intertidal temperature sensing this month?"],
}


def build(root: Path) -> Paths:
    """Write the demo memory folder, inbox and a few past sessions under `root`."""
    paths = Paths(memory_dir=root / "memory", projects_dir=root / "projects", data_dir=root / "data")
    paths.memory_dir.mkdir(parents=True, exist_ok=True)
    today = date.today()
    index = ["# Memory index", ""]
    for number, section in enumerate(SECTIONS):
        index.append(f"## {section}")
        for name, title, sec, mem_type, days, description, body in MEMORIES:
            if sec != number:
                continue
            when = (today - timedelta(days=days)).isoformat()
            text = render(name, description, mem_type, f"{body}\n\nLast updated {when}.")
            file = paths.memory_dir / f"{name}.md"
            file.write_text(text, encoding="utf-8")
            born = time.time() - 86400 * min(150, days + (sum(map(ord, name)) * 37) % 110)   # first saved some time before its last update
            os.utime(file, (born, born))
            index.append(f"- [{title}]({name}.md) — {description}")
        index.append("")
    paths.index_file.write_text("\n".join(index), encoding="utf-8")

    paths.inbox_dir.mkdir(exist_ok=True)
    for name, description, mem_type, body, reason in INBOX:
        extra = {"proposed": today.isoformat(), "reason": reason}
        (paths.inbox_dir / f"{name}.md").write_text(render(name, description, mem_type, body, extra), encoding="utf-8")

    for number, (title, project, days, turns) in enumerate(SESSIONS):
        folder = paths.projects_dir / f"-home-sam-code-{project}"
        folder.mkdir(parents=True, exist_ok=True)
        start = datetime.now(timezone.utc) - timedelta(days=days)
        lines = [json.dumps({"type": "ai-title", "aiTitle": title}, separators=(",", ":"))]
        for step, (role, text) in enumerate(turns):
            content = text if role == "user" else [{"type": "text", "text": text}]
            lines.append(json.dumps({
                "type": role, "message": {"role": role, "content": content},
                "timestamp": (start + timedelta(minutes=step)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "cwd": f"/home/sam/code/{project}", "entrypoint": "cli"}, separators=(",", ":")))
        if number == 0:                                    # the skills it could use, and the ones that were used
            stamp = lambda when: when.strftime("%Y-%m-%dT%H:%M:%SZ")
            offered = "\n".join(f"- {name}: {text}" for name, text in DEMO_OFFERED.items())
            lines.append(json.dumps({"type": "attachment", "timestamp": stamp(start), "entrypoint": "cli",
                                     "attachment": {"type": "skill_listing", "content": offered, "names": list(DEMO_OFFERED)}},
                                    separators=(",", ":")))
            for name, who, ago in DEMO_USES:
                content = (f"<command-message>{name}</command-message>\n<command-name>/{name}</command-name>" if who == "user"
                           else [{"type": "tool_use", "name": "Skill", "input": {"skill": name}}])
                lines.append(json.dumps({"type": who, "message": {"role": who, "content": content}, "entrypoint": "cli",
                                         "timestamp": stamp(datetime.now(timezone.utc) - timedelta(days=ago)),
                                         "cwd": f"/home/sam/code/{project}"}, separators=(",", ":")))
        (folder / f"demo-session-{number + 1}.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    installed = {}
    for plugin in DEMO_PLUGINS:
        installed[f"{plugin}@demo"] = [{"installPath": str(root / "plugins" / plugin)}]
    folders = [(root / "skills" / name, name, text) for name, text in DEMO_SKILLS] + [
        (root / "plugins" / plugin / "skills" / name, name, text) for plugin, items in DEMO_PLUGINS.items() for name, text in items]
    for folder, name, description in folders:
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "SKILL.md").write_text(f"---\nname: {name}\ndescription: {description}\n---\n\nMade-up demo skill.\n",
                                         encoding="utf-8")
    (root / "plugins" / "installed_plugins.json").write_text(json.dumps({"plugins": installed}), encoding="utf-8")
    paths.data_dir.mkdir(parents=True, exist_ok=True)
    (paths.data_dir / "skills.json").write_text(json.dumps({"favourites": ["yours:::plot-tide-data"]}), encoding="utf-8")
    kinds = []
    for number, (name, description, times, status) in enumerate(DEMO_REPEATS):
        sessions = [{"id": f"demo-{number}-{k}", "ts": (datetime.now(timezone.utc) - timedelta(days=3 * k + number)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                     "example": example} for k, example in enumerate((DEMO_EXAMPLES.get(name) or [description]) * times)][:times]
        kinds.append({"id": f"p{number + 1}", "name": name, "description": description, "status": status, "sessions": sessions})
    private_dir(paths.data_dir)
    sorted_ids = {s["id"]: time.time() for kind in kinds for s in kind["sessions"]}        # the sessions the repeats were found in
    (paths.data_dir / "patterns.json").write_text(json.dumps({"patterns": kinds, "seen": sorted_ids, "last_scan": time.time()}),
                                                  encoding="utf-8")
    # what the nightly read would have left: a line on each session, two notes that disagree, an earlier version
    summaries = ["Compared housings for the logger without a 3D printer and settled on PVC pipe with a cable gland.",
                 "Traced the salinity drift to the probe warming in the sun; added a temperature correction.",
                 "Reshaped the deployment files into one tidy table with a row per reading.",
                 "Outlined a 20 minute seminar talk in five parts, with the demo kept offline."]
    told = {}
    for number, (title, project, days, _) in enumerate(SESSIONS):
        when = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
        told[f"demo-session-{number + 1}"] = {"ts": when, "project": project, "title": title,
                                               "summary": summaries[number % len(summaries)]}
    (paths.data_dir / "digest.json").write_text(json.dumps({"sessions": told, "seen": {}, "last_run": time.time()}),
                                                encoding="utf-8")
    import hashlib
    from .store import _read_text
    a, b = (_read_text(paths.memory_dir / f"{name}.md") for name in ("field-season", "tide-pool-logger"))
    key = hashlib.sha256((a + "\x00" + b).encode("utf-8")).hexdigest()[:24]
    (paths.data_dir / "contradictions.json").write_text(json.dumps({"asked": {key: time.time()}, "found": [
        {"key": key, "a": "field-season", "b": "tide-pool-logger",
         "what": "Field season says hardware must be tested by late February; Tide pool logger plans its pressure test for March."}]}),
        encoding="utf-8")
    paths.replaced_dir.mkdir(parents=True, exist_ok=True)
    earlier = (today - timedelta(days=30)).strftime("%Y%m%d")
    (paths.replaced_dir / f"short-answers.{earlier}-090000-000000.md").write_text(
        render("short-answers", "Keep replies short", "feedback", "Sam prefers short replies."), encoding="utf-8")
    return paths
