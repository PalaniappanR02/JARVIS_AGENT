from __future__ import annotations

from copy import deepcopy


_WORKSPACES: dict[str, dict] = {
    "developer": {
        "id": "developer",
        "name": "Developer",
        "tagline": "Build strong engineering habits and software projects.",
        "focus": ["Repository understanding", "Debugging and code explanation", "Project scaffolding", "Tests and Git workflows", "Technical documentation"],
        "available_now": ["Typed task plans", "Bounded file and filename discovery", "Explicit notes and progress records", "Local task and reminder history"],
        "not_yet_available": ["Reading source-code contents", "Running tests", "Git integration", "Project scaffolding"],
        "planner_guidance": "Help with software engineering learning and planning. The registered JARVIS tools cannot read source-code contents, run tests, change Git state, or scaffold projects. Do not claim those operations were performed. Ask the user to provide relevant code or test output when needed, and label advice as guidance.",
    },
    "placement_trainer": {
        "id": "placement_trainer",
        "name": "Placement Trainer",
        "tagline": "Track preparation for software engineering interviews and placements.",
        "focus": ["DSA roadmap", "Aptitude practice", "Mock interviews", "Resume feedback", "Weakness tracking"],
        "available_now": ["Study goals and progress records", "Workspace-specific explicit memories", "Local task planning and reminders"],
        "not_yet_available": ["LeetCode account sync", "Built-in question bank or scoring", "Mock interview sessions", "Resume parsing or evaluation"],
        "planner_guidance": "Help the user plan placement preparation and review manually supplied progress. JARVIS has no LeetCode connector, built-in DSA or aptitude bank, mock-interview session, or resume evaluator. Do not imply account access or automatic progress sync.",
    },
    "higher_studies": {
        "id": "higher_studies",
        "name": "Higher Studies",
        "tagline": "Organize advanced CS, mathematics, GATE, and AI/ML learning goals.",
        "focus": ["Advanced computer science", "Mathematics", "GATE preparation", "Research papers", "AI/ML learning"],
        "available_now": ["Study goals and progress records", "Workspace-specific explicit memories", "Local task planning and reminders"],
        "not_yet_available": ["GATE syllabus or question-bank integration", "Paper/PDF ingestion or annotation", "Scholarly-source search", "Automatic academic progress"],
        "planner_guidance": "Help structure study plans from information the user provides. JARVIS has no GATE content provider, paper library, PDF ingestion, citation verification, or scholarly search integration. Do not claim a paper has been read unless its relevant text was supplied and analyzed.",
    },
    "hackathon_builder": {
        "id": "hackathon_builder",
        "name": "Hackathon Builder",
        "tagline": "Turn a user-provided problem into a scoped prototype plan.",
        "focus": ["Problem framing", "Competitor evidence", "Feature selection", "Architecture", "Prototype, test, and pitch plans"],
        "available_now": ["Task planning", "Approved public-page reading foundation", "Local goals and progress records"],
        "not_yet_available": ["Competitor research workflow", "Code generation or project scaffolding", "Third-party API integrations", "Test execution or deployment", "Pitch/deck generation"],
        "planner_guidance": "Help organize hackathon ideas and plans from user-provided requirements. JARVIS has no competitor-search workflow, code generator, third-party API integration, test runner, deployment flow, or pitch generator. Keep unverified market claims clearly labeled and do not invent research.",
    },
}


def workspace_ids() -> tuple[str, ...]:
    return tuple(_WORKSPACES)


def get_workspace(workspace_id: str) -> dict:
    try:
        return deepcopy(_WORKSPACES[workspace_id])
    except KeyError as exc:
        raise ValueError("Unknown JARVIS workspace") from exc


def list_workspaces() -> list[dict]:
    return [get_workspace(workspace_id) for workspace_id in _WORKSPACES]


def planner_context(workspace_id: str) -> dict[str, str]:
    workspace = get_workspace(workspace_id)
    return {
        "id": workspace["id"],
        "name": workspace["name"],
        "guidance": workspace["planner_guidance"],
    }
