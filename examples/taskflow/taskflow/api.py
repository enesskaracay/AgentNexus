"""The small TaskFlow API used by the offline coding workflow."""


def create_task(title: str) -> dict[str, str]:
    if not title.strip():
        raise ValueError("Task title cannot be blank.")
    return {"title": title.strip(), "status": "open"}
