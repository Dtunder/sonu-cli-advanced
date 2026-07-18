def check_prompt_alignment(prompt_text: str) -> bool:
    """
    Checks if the prompt is aligned correctly for prompt caching.
    Static content like SYSTEM_INSTRUCTION must be at the very top.
    Returns True if aligned correctly, False otherwise.
    """
    prompt_text = prompt_text.strip()

    static_markers = [
        "Du bist Sonu",
        "=== ERWÄHLTE EXPERTEN-SKILL-REGELN",
        "=== ERMITTELTER SYSTEMKONTEXT"
    ]

    first_marker_pos = -1
    for marker in static_markers:
        pos = prompt_text.find(marker)
        if pos != -1:
            if first_marker_pos == -1 or pos < first_marker_pos:
                first_marker_pos = pos

    if first_marker_pos == -1:
        return True

    if first_marker_pos > 0:
        preceding = prompt_text[:first_marker_pos].strip()
        if len(preceding) > 0:
            return False

    return True
